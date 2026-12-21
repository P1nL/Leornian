import asyncio
import json
import subprocess
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from test_generated_lessons import execute
from test_generated_lessons import lesson_setup as lesson_setup
from test_web_browser import workspace_home as workspace_home

from leornian.entrypoints.api import create_app
from leornian.modules.learning.portfolio_works import Works
from leornian.platform.config import Settings
from leornian.shared_kernel.errors import BusinessError


def _key():
    return {"Idempotency-Key": str(uuid4())}


def test_internal_work_survives_course_changes_and_versions_are_isolated(
    lesson_setup, session, workflow,
):
    tutor, settings, plan, *_ = lesson_setup
    client = TestClient(create_app(settings))
    client.headers["Authorization"] = f"Bearer {session.token}"
    foreign = {"Authorization": f"Bearer {workflow.create_session('Other').token}"}
    create = _key()
    data = {"title": "旅行记"}
    first = client.post("/v1/works", json=data, headers=create).json()
    assert client.post("/v1/works", json=data, headers=create).json()["id"] == first["id"]
    assert client.post("/v1/works", json={"title": "他作"}, headers=create).status_code == 409
    base = "/v1/works/" + first["id"]
    assert not first["links"]
    assert client.get("/v1/works", headers=foreign).json() == []
    draft = {
        "title": "旅行记", "parent_version_id": None, "content": "I went to…",
        "expected_revision": 0,
    }
    url = base + "/document"
    assert client.put(url, json=draft, headers=foreign).status_code == 404
    saved = client.put(url, json=draft).json()
    assert client.put(url, json=draft).json() == saved
    assert client.put(url, json={**draft, "content": "旧稿"}).status_code == 409
    request = _key()
    revisions = base + "/versions"
    assert client.post(revisions, headers=request, json=draft).status_code == 409
    draft["expected_revision"] = saved["revision"]
    original = client.post(revisions, headers=request, json=draft).json()
    assert original["version"] == 1 and original["link"] is None
    assert client.post(revisions, headers=request, json=draft).json() == original
    assert client.get(url).json()["content"] == draft["content"]
    assert client.get(revisions + "/" + original["id"], headers=foreign).status_code == 404
    link = {"plan_id": str(plan.id), "plan_revision": 1, "node_key": "paths"}
    assert client.put(base + "/links", json=link).status_code == 404
    tutor.confirm_plan(session.token, plan.id, 1)
    assert client.put(base + "/links", json=link).json()["links"] == [link]
    assert client.put(base + "/links", json=link, headers=foreign).status_code == 404
    second = client.post("/v1/works", json={**data, "link": link}, headers=_key()).json()
    assert len(client.get("/v1/works").json()) == 2
    another = "/v1/works/" + second["id"]
    assert client.get(another + "/document").json()["content"] == ""
    draft.update(content="新版本", parent_version_id=original["id"], expected_revision=0, link=link)
    assert client.put(another + "/document", json=draft).status_code == 409
    draft["expected_revision"] = client.put(url, json=draft).json()["revision"]
    formal = client.post(revisions, headers=_key(), json=draft).json()
    assert formal["version"] == 2 and formal["link"] == link
    independent = client.post(
        another + "/versions", headers=_key(),
        json={**draft, "parent_version_id": None, "expected_revision": 0},
    ).json()
    assert independent["version"] == 1
    details = f"/v1/portfolio/versions/{formal['id']}"
    assert client.get(details + f"/changes?base_id={independent['id']}").status_code == 404
    review = client.post(details + "/review", json={"level": "stage"}, headers=_key()).json()
    sent, = execute(tutor, settings, UUID(review["run_id"]), {
        "summary": "评阅", "next_step": "继续",
        "checks": [{"index": 1, "verdict": "met", "evidence": "新版本", "feedback": "已核实"}],
    })
    assert "previous" not in json.loads(sent["messages"][-1]["content"])
    assert client.request("DELETE", base + "/links", json=link).json()["links"] == []
    assert client.get(url).json()["link"] is None
    assert client.put(url, json={**draft, "parent_version_id": formal["id"],
                                 "expected_revision": 0}).status_code == 409
    assert client.delete(f"/v1/goals/{plan.goal_id}").is_success
    assert client.get(details).status_code == 404
    assert client.get(another + "/document").json()["link"] is None
    assert client.get(url).json()["content"] == "新版本"
    assert len(client.get(revisions).json()) == 2


def test_work_threads_preserve_native_history_and_reject_other_work(
    database, workspace_home, session, tmp_path,
):
    from deeptutor.services.session import get_session_store

    owner = tmp_path / "owner.json"
    owner.write_text(json.dumps({"actor": str(session.actor.id)}))
    client = TestClient(create_app(Settings(
        database_url=database.url, workspace_home=str(workspace_home),
        workspace_owner_file=str(owner),
    )))
    client.headers["Authorization"] = f"Bearer {session.token}"
    work, other = [
        client.post("/v1/works", json={"title": title}, headers=_key()).json()
        for title in ("文章", "数学")
    ]
    path = f"/v1/works/{work['id']}/threads"
    root = client.post(path, json={})
    assert root.status_code == 200, root.text
    sid = root.json()["session_id"]
    anchor = {"path": "第一章", "start_offset": 1, "selection_length": 5, "revision": "1"}
    selection = client.post(path, json=anchor).json()["session_id"]
    assert selection != sid and client.post(path, json=anchor).json()["session_id"] == selection
    store = get_session_store()
    asyncio.run(store.add_message(sid, "user", "第一章写了什么？"))
    whole = client.post(path, json={}).json()
    assert whole["session_id"] == sid
    assert whole["related"] == [{**anchor, "session_id": selection, "link": None}]
    assert client.post(f"/v1/works/{other['id']}/threads", json={}).json()["related"] == []
    assert len(asyncio.run(store.get_messages_for_context(sid))) == 1
    assert not asyncio.run(store.get_messages_for_context(selection))
    with database.transaction(snapshot=True) as connection:
        works = Works(connection)
        works.require_thread(session.actor, UUID(work["id"]), sid)
        with pytest.raises(BusinessError):
            works.require_thread(session.actor, UUID(other["id"]), sid)


def test_local_uncommitted_snapshot_preview_and_targeted_undo(
    database, workspace_home, session, tmp_path, workflow,
):
    owner = tmp_path / "owner.json"
    owner.write_text(json.dumps({"actor": str(session.actor.id)}))
    client = TestClient(create_app(Settings(
        database_url=database.url, workspace_home=str(workspace_home),
        workspace_owner_file=str(owner),
    )))
    client.headers["Authorization"] = f"Bearer {session.token}"
    folder = tmp_path / "local"
    folder.mkdir()
    original = folder / "data.csv"
    original.write_bytes(b"\xef\xbb\xbfcol\r\n1\r\n")
    subprocess.run(["git", "init", "--quiet"], cwd=folder, check=True)
    subprocess.run(["git", "add", "data.csv"], cwd=folder, check=True)
    subprocess.run(
        ["git", "-c", "user.name=Student", "-c", "user.email=student@example.invalid",
         "-c", "commit.gpgsign=false", "commit", "-qm", "First sample"],
        cwd=folder, check=True,
    )
    baseline = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=folder, text=True)
    (folder / "scan.pdf").write_bytes(b"%PDF-1.4\n%%EOF")
    (folder / "photo.png").write_bytes(b"<html>")
    work = client.post("/v1/host/open", json={"path": str(folder)}).json()
    base = f"/v1/host/works/{work['id']}"
    response = client.get(base + "/preview?path=scan.pdf")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-type"] == "application/pdf"
    assert not client.get(base + "/preview?path=photo.png").is_success
    assert not client.get(base + "/preview?path=../owner.json").is_success
    file = client.get(base + "/file?path=data.csv").json()
    command = str(uuid4())
    edit = client.put(base + "/file", json={
        "path": file["path"], "expected_revision": file["revision"],
        "content": "col\r\n2\r\n", "command_id": command,
    }).json()
    url = base + "/changes/" + command
    foreign = {"Authorization": f"Bearer {workflow.create_session('Other').token}"}
    assert not client.get(url, headers=foreign).is_success
    info = client.get(url).json()
    assert info["before"] == file["content"] and info["current"] == edit["content"]
    snapshot = {
        "title": "数据", "content": "data.csv", "parent_version_id": None,
        "expected_revision": 0, "local_revisions": {"data.csv": edit["revision"]},
    }
    versions = f"/v1/works/{work['id']}/versions"
    saved = client.post(versions, json=snapshot, headers=_key()).json()
    assert saved["local_files"] == {"data.csv": edit["content"]}
    assert saved["git_commit"] == baseline.strip()
    assert saved["git_changes"] == ["data.csv"]
    original.write_bytes(b"other")
    request = url + "/undo?command_id=" + str(uuid4())
    assert client.post(request).status_code == 409
    assert client.get(url).json()["changed"] and original.read_bytes() == b"other"
    original.write_bytes(b"\xef\xbb\xbfcol\r\n2\r\n")
    assert client.post(request).status_code == 204
    assert client.post(request).status_code == 204
    assert original.read_bytes() == b"\xef\xbb\xbfcol\r\n1\r\n"
    assert client.get(versions + "/" + saved["id"]).json() == saved
    assert client.delete(base).status_code == 204
    assert not client.get(url).is_success
    assert original.is_file()
