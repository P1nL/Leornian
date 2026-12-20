import json
from uuid import UUID, uuid4

import httpx
import pytest
from test_deeptutor_browser import workspace_home as workspace_home
from test_dt_model_protocols import responses_result, sse_response
from test_workspace_models import saved_provider as saved_provider

from leornian.bootstrap.model_tests import ModelTestWorkflow

PATH = "/v1/workspace-model-tests"
REQUEST = {"profile_id": "lang", "model_id": "target", "allow_billable": True}


@pytest.fixture
def probe(database, saved_provider, monkeypatch):
    client, catalog, settings = saved_provider
    monkeypatch.setattr("leornian.agent_runtime.gateway.resolve_destination", lambda *_: "1.1.1.1")

    def configure(current):
        current["services"]["llm"].update(
            active_profile_id="lang", active_model_id="other", profiles=[{
                "id": "lang", "name": "Language", "binding": "openai",
                "models": [
                    {"id": key, "name": key, "model": key + "-language",
                     "provider_ref": {"connection_id": "shared"},
                     "course_token_rates": {"currency": "USD", "input": 2, "output": 8}}
                    for key in ("other", "target")
                ],
            }],
        )

    catalog.update(configure)
    client.headers["Idempotency-Key"] = str(uuid4())
    return client, catalog, ModelTestWorkflow(database, settings)


def test_explicit_workspace_probe_uses_selected_model_and_real_tool_continuation(probe, workflow):
    client, _, tests = probe
    assert client.post(PATH, json={**REQUEST, "allow_billable": False}).status_code == 422
    assert client.get(PATH).json() == []
    response = client.post(PATH, json=REQUEST)
    assert response.status_code == 202, response.text
    test_id = response.json()["id"]
    assert client.post(PATH, json=REQUEST).json()["id"] == test_id
    assert client.post(PATH, json={**REQUEST, "model_id": "other"}).status_code == 409
    assert client.get("/v1/model-connection-tests").json() == []
    other = workflow.create_session("Another learner")
    assert client.get(
        PATH + "/" + test_id, headers={"Authorization": "Bearer " + other.token},
    ).status_code == 404
    sent = []

    def receive(request):
        wire = json.loads(request.content)
        assert request.url.path == "/v1/responses"
        assert wire["model"] == "target-language" and wire["stream"]
        sent.append(wire)
        if len(sent) == 1:
            response = responses_result('{"ok":true}')
            response["usage"]["input_tokens_details"] = {"cached_tokens": 4}
            return sse_response({"type": "response.completed", "response": response})
        if len(sent) == 2:
            assert wire["tools"][0]["name"] == "learning_get_context"
            return httpx.Response(200, json=responses_result(output=[{
                "type": "function_call", "call_id": "t1", "name": "learning_get_context",
                "arguments": "{}",
            }]))
        result = wire["input"][-1]
        assert result["type"] == "function_call_output" and result["call_id"] == "t1"
        probe_code = json.loads(result["output"])["probe_code"]
        return httpx.Response(200, json=responses_result(probe_code))

    for _ in range(4):
        tests.execute(UUID(test_id), httpx.MockTransport(receive))
    assert len(sent) == 3
    row = client.get(PATH + "/" + test_id).json()
    assert row == client.get(PATH).json()[0]
    assert row["current"] and row["status"] == "succeeded"
    result = row["result"]
    assert result["protocol"] == "openai_responses"
    for key in ("streaming", "structured_output", "tool_selection", "tool_roundtrip"):
        assert result[key] == "observed"
    assert len(result["calls"]) == 3
    first = result["calls"][0]
    assert first["usage"]["cached_tokens"] == 4
    assert first["currency"] == "USD" and first["cost"] == pytest.approx(62 / 1_000_000)


@pytest.mark.parametrize("outcome", ["unsupported", "unknown", "changed"])
def test_workspace_probe_stops_on_rejection_uncertain_delivery_or_catalog_change(probe, outcome):
    client, catalog, tests = probe
    test_id = client.post(PATH, json=REQUEST).json()["id"]
    sent = []

    def receive(request):
        sent.append(request.url.path)
        if outcome == "unsupported":
            return httpx.Response(400, json={"error": {
                "code": "unsupported_parameter", "param": "response_format",
            }})
        if outcome == "unknown":
            raise httpx.ReadTimeout("lost")
        return httpx.Response(200, json=responses_result('{"ok":true}'))

    tests.execute(UUID(test_id), httpx.MockTransport(receive))
    if outcome == "changed":
        catalog.update(lambda data: data["connections"][0].update(base_url="https://other.example"))
    tests.execute(UUID(test_id), httpx.MockTransport(receive))
    row = client.post(PATH, json=REQUEST).json()
    assert sent == ["/v1/responses"]
    assert row["status"] == ("unknown" if outcome == "unknown" else "failed")
    assert row["current"] == (outcome != "changed")
    assert row["result"]["streaming"] == "unknown"
    assert row["result"]["structured_output"] == (
        "observed" if outcome == "changed" else outcome
    )
    assert row["result"]["calls"][-1]["status"] == {
        "changed": "not_sent", "unsupported": "failed_known", "unknown": "unknown",
    }[outcome]


def test_expiring_second_call_keeps_first_observation_and_never_dispatches_third(probe, database):
    client, _, tests = probe
    test_id = UUID(client.post(PATH, json=REQUEST).json()["id"])
    sent = []

    def receive(request):
        sent.append(request.url.path)
        if len(sent) == 1:
            return httpx.Response(200, json=responses_result('{"ok":true}'))
        with database.transaction() as connection:
            connection.execute(
                "UPDATE platform.model_connection_tests SET deadline_at=now()-interval '1 second' "
                "WHERE id=%s", (test_id,),
            )
        assert tests.expire_unknowns() == 1
        pending = client.get(f"{PATH}/{test_id}").json()
        assert pending["status"] == "unknown"
        assert pending["result"]["calls"][1]["status"] == "unknown"
        return httpx.Response(200, json=responses_result(output=[{
            "type": "function_call", "call_id": "late", "name": "learning_get_context",
            "arguments": "{}",
        }]))

    for _ in range(3):
        tests.execute(test_id, httpx.MockTransport(receive))
    row = client.get(f"{PATH}/{test_id}").json()
    assert len(sent) == 2 and row["status"] == "unknown"
    assert row["result"]["structured_output"] == "observed"
    assert row["result"]["tool_selection"] == "unknown"
    assert [c["status"] for c in row["result"]["calls"]] == ["result_recorded"] * 2
