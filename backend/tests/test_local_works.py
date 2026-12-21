import json
import subprocess
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from test_web_browser import workspace_home as workspace_home

from leornian.entrypoints.api import create_app
from leornian.platform.config import Settings


@pytest.fixture
def local_client(database, workspace_home, session, tmp_path):
    owner = tmp_path / "owner.json"
    owner.write_text(json.dumps({"actor": str(session.actor.id)}))
    client = TestClient(create_app(Settings(
        database_url=database.url, workspace_home=str(workspace_home),
        workspace_owner_file=str(owner),
    )))
    client.headers["Authorization"] = f"Bearer {session.token}"
    return client


def test_open_reuse_edit_conflict_replay_and_unlink(local_client, tmp_path, workflow):
    client = local_client
    root = tmp_path / "工程"
    response = client.post("/v1/host/open", json={"path": str(root), "create": True})
    assert response.status_code == 200, response.text
    work_id = response.json()["id"]
    assert client.post("/v1/host/open", json={"path": str(root)}).json()["id"] == work_id
    url = f"/v1/host/works/{work_id}"
    edit = {"command_id": str(uuid4()), "path": "src/lesson.md",
            "expected_revision": None, "content": "开始学习"}
    saved = client.put(f"{url}/file", json=edit)
    assert saved.status_code == 200, saved.text
    revision = saved.json()["revision"]
    file = root / "src/lesson.md"
    assert file.read_text(encoding="utf8") == edit["content"]
    assert client.get(f"{url}/tree").json()["entries"] == [
        {"path": "src", "name": "src", "directory": True},
    ]
    thread = client.post(f"/v1/works/{work_id}/threads", json={}).json()["session_id"]
    bound = {"work_id": work_id, "path": edit["path"], "revision": revision}
    assert client.put(f"/v1/collaboration/context/{thread}", json=bound).status_code == 204
    assert client.put(f"/v1/collaboration/context/{uuid4().hex}", json=bound).status_code == 404
    file.write_text("外部修改", encoding="utf8")
    assert client.put(f"{url}/file", json=edit).json() == saved.json()
    changed = {
        **edit, "command_id": str(uuid4()), "expected_revision": revision, "content": "旧建议",
    }
    assert client.put(f"{url}/file", json=changed).status_code == 409
    assert client.put(f"/v1/collaboration/context/{thread}", json=bound).status_code == 409
    assert file.read_text(encoding="utf8") == "外部修改"
    other = workflow.create_session("Second owner")
    assert client.get(f"{url}/tree", headers={
        "Authorization": f"Bearer {other.token}",
    }).status_code == 401
    assert client.delete(url).status_code == 204
    assert file.exists() and client.get(f"{url}/tree").status_code == 404
    assert client.post("/v1/host/open", json={"path": str(root)}).json()["id"] != work_id


def test_replaced_project_does_not_inherit_the_original_work(local_client, tmp_path):
    client = local_client
    root = tmp_path / "Ledger"
    create = {"path": str(root), "create": True}
    work_id = client.post("/v1/host/open", json=create).json()["id"]
    old = tmp_path / "Previously opened"
    root.rename(old)
    assert client.post("/v1/host/open", json=create).status_code == 409
    assert not root.exists()
    root.mkdir()
    (root / "new.txt").write_text("New project")
    assert client.post("/v1/host/open", json={"path": str(root)}).status_code == 409
    assert not client.get(f"/v1/host/works/{work_id}/tree").is_success
    assert client.delete(f"/v1/host/works/{work_id}").status_code == 204
    reopened = client.post("/v1/host/open", json={"path": str(root)}).json()
    assert reopened["id"] != work_id
    assert old.exists() and (root / "new.txt").read_text() == "New project"
    reserved = root / ".git"
    refused = client.post("/v1/host/open", json={"path": str(reserved), "create": True})
    assert refused.status_code == 422
    assert not reserved.exists()


def test_single_file_and_repository_scope(local_client, tmp_path):
    client = local_client
    root = tmp_path / "project"
    root.mkdir()
    file = root / "item.md"
    file.write_bytes(b"\xef\xbb\xbfhello")
    (root / "other.md").write_text("second")
    work_id = client.post("/v1/host/open", json={"path": str(file)}).json()["id"]
    url = f"/v1/host/works/{work_id}"
    assert client.get(f"{url}/file", params={"path": "other.md"}).status_code == 404
    current = client.get(f"{url}/file", params={"path": file.name}).json()
    assert current["content"] == "hello"
    assert client.put(f"{url}/file", json={
        "command_id": str(uuid4()), "path": file.name, "expected_revision": current["revision"],
        "content": "second",
    }).status_code == 200
    assert file.read_bytes() == b"\xef\xbb\xbfsecond"
    assert client.get(f"{url}/file", params={"path": file.name}).status_code == 200
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    folder = client.post("/v1/host/open", json={"path": str(root)}).json()["id"]
    url = f"/v1/host/works/{folder}"
    assert "item.md" in client.get(f"{url}/git?view=status").json()["output"]
    for name in ("../owner.json", ".git/HEAD", str(tmp_path / "owner.json")):
        assert client.get(f"{url}/file", params={"path": name}).status_code == 422
