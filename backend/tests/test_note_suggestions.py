import json
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from leornian.agent_runtime.contracts import Receipt
from leornian.agent_runtime.repository import Runs
from leornian.bootstrap.model_configuration import ModelConfigurationWorkflow
from leornian.bootstrap.note_suggestions import NoteSuggestions
from leornian.entrypoints.api import create_app
from leornian.platform.config import Settings
from leornian.platform.model_contracts import ModelConnectionInput, ModelProfileInput

TEXT = "👩 这里读出值。\n永远不应发送的另一段。"
AFTER = "按键读取字典里的值。"


@pytest.fixture
def note(database, session, tmp_path):
    settings = Settings(
        database_url=database.url, model_configuration_mode="user",
        workspace_owner_file=str(tmp_path / "identity.json"),
    )
    models = ModelConfigurationWorkflow(database, settings)
    connection = models.create_connection(
        session.token, str(uuid4()), ModelConnectionInput(
            label="Offline tutor test", protocol="chat_completions",
            base_url="http://127.0.0.1:1/v1", region="custom", enabled=True, local_endpoint=True,
            api_key="offline-only-token",
        ),
    )
    models.save_profile(session.token, str(uuid4()), ModelProfileInput(
        label="Tutor", connection_id=connection.id, model="fixture",
        operation="chat", roles=["tutor.v1"], enabled=True, allow_private_material=True,
        context_tokens=65536, max_output_tokens=8192,
    ))
    note = f"/v1/study-notes/{uuid4()}"
    with TestClient(create_app(settings)) as client:
        client.headers["Authorization"] = "Bearer " + session.token
        response = client.put(note, json={
            "title": "私密标题", "body": TEXT, "expected_revision": 0,
        })
        assert response.is_success
        yield client, note, NoteSuggestions(database, settings)


def selection():
    return {
        "id": str(uuid4()), "base_revision": 1, "start_offset": 2, "before_text": "这里读出值。",
        "instruction": "说清楚读的是字典", "allow_external": True,
    }


def suggestion(after=AFTER):
    return {"choices": [{
        "message": {"role": "assistant", "content": json.dumps({"replacement": after})},
        "finish_reason": "stop",
    }]}


def note_body(client, path):
    return next(n for n in client.get("/v1/study-notes").json()
                if n["id"] == path.rsplit("/", 1)[-1])["body"]


def test_note_suggestion_only_sends_selected_text_and_needs_learner_acceptance(note, workflow):
    client, path, worker = note
    request = selection()
    root = path + "/suggestions"
    assert client.post(root, json={**request, "allow_external": False}).status_code == 422
    response = client.post(root, json=request)
    assert response.status_code == 202, response.text
    receipt = response.json()
    assert receipt["state"] == "queued"
    assert client.post(root, json=request).json() == receipt
    key = UUID(receipt["id"])
    sent = []

    def provider(http_request):
        wire = json.loads(http_request.content)
        assert not wire.get("tools")
        sent.append(json.loads(wire["messages"][-1]["content"]))
        return httpx.Response(200, json=suggestion(), headers={"x-request-id": "fixture-only"})

    queued = []
    worker.relay(queued.append, 600)
    assert key in queued
    transport = httpx.MockTransport(provider)
    worker.execute(key, transport)
    worker.execute(key, transport)
    assert sent == [{"selected_passage": request["before_text"],
                     "edit_direction": request["instruction"]}]
    assert client.get(root + "/" + receipt["id"]).json()["state"] == "ready"
    [proposal] = client.get(path + "/proposals").json()
    assert proposal["generated"] and proposal["after_text"] == AFTER
    assert note_body(client, path) == TEXT
    assert client.put(path + f"/proposals/{key}?accept=true").json()["body"] == (
        "👩 " + AFTER + "\n永远不应发送的另一段。"
    )
    other = workflow.create_session("Another notes owner")
    rejected = client.get(root + "/" + receipt["id"], headers={
        "Authorization": "Bearer " + other.token,
    })
    assert rejected.status_code == 404


def test_note_suggestion_with_changed_source_does_not_create_proposal(note):
    client, path, worker = note
    data = selection()
    root = path + "/suggestions"
    assert client.post(root, json=data).status_code == 202

    def provider(_):
        assert client.put(path, json={
            "title": "已更新", "body": "新的来源段落", "expected_revision": 1,
        }).is_success
        return httpx.Response(200, json=suggestion())

    worker.execute(UUID(data["id"]), httpx.MockTransport(provider))
    assert client.get(f"{root}/{data['id']}").json()["state"] == "stale"
    assert client.get(path + "/proposals").json() == []
    assert note_body(client, path) == "新的来源段落"


def test_unknown_note_suggestion_never_resends_and_checks_original_late_result(note, database):
    client, path, worker = note
    root, data = path + "/suggestions", selection()
    assert client.post(root, json=data).status_code == 202
    attempts = 0

    def timeout(request):
        nonlocal attempts
        attempts += 1
        raise httpx.ReadTimeout("lost response", request=request)

    key = UUID(data["id"])
    transport = httpx.MockTransport(timeout)
    worker.execute(key, transport)
    assert client.get(f"{root}/{key}").json()["state"] == "unknown"
    assert client.post(root, json=data).json()["state"] == "unknown"
    assert not client.post(root, json={**data, "id": str(uuid4())}).is_success
    worker.execute(key, transport)
    assert attempts == 1 and client.get(path + "/proposals").json() == []
    with database.transaction() as db:
        call = Runs(db).operation(key)
    recorded = Receipt(http_status=200, body=json.dumps(suggestion()))
    worker.finish(key, call, recorded)
    worker.finish(key, call, recorded)
    assert client.get(f"{root}/{key}").json()["state"] == "ready"
    assert len(client.get(path + "/proposals").json()) == 1
    assert attempts == 1 and note_body(client, path) == TEXT
