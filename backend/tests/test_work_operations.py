import subprocess
import sys
from dataclasses import replace
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from test_generated_lessons import lesson_setup as lesson_setup
from test_web_browser import workspace_home as workspace_home
from test_workspace_models import saved_provider as saved_provider
from test_workspace_models import select_course_flash

from leornian.agent_runtime.collaboration import Collaboration
from leornian.agent_runtime.dialogue import DialogueTurn
from leornian.agent_runtime.user_waits import UserWait
from leornian.bootstrap.work_actions import WorkActions
from leornian.bootstrap.work_context import WORK_DATA, WorkTurn, scope_work_history
from leornian.modules.execution.work_operations import WorkAction, WorkOperations
from leornian.platform.models import UserModels
from leornian.shared_kernel.errors import BusinessError


@pytest.fixture
def project(database, saved_provider, session, tmp_path):
    client, catalog, settings = saved_provider
    catalog.update(select_course_flash)
    path = tmp_path / "Ledger"
    path.mkdir()
    (path / "main.py").write_text("value = 21\n")
    (path / ".env").write_text("offline-only")
    work_id = UUID(client.post("/v1/host/open", json={"path": str(path)}).json()["id"])
    thread = client.post(f"/v1/works/{work_id}/threads", json={}).json()["session_id"]
    assert client.put(f"/v1/collaboration/context/{thread}", json={
        "work_id": str(work_id),
    }).status_code == 204
    with database.transaction() as connection:
        binding = UserModels(connection, settings).binding(session.actor, "tutor.v1")
    actions = WorkActions(
        database, settings, session.actor.id, thread, str(uuid4()), work_id, binding,
    )
    return client, path, actions


def configure(client, thread, access, approval="ask"):
    url = f"/v1/collaboration/sessions/{thread}?surface=work"
    state = client.get(url).json()
    result = client.patch(url, json={
        "approval": approval, "access": access, "expected_revision": state["revision"],
        "generation": state["generation"], "defaults_revision": state["defaults_revision"],
    })
    assert result.status_code == 200, result.text
    return result.json()


def execute(actions, row, answer=None):
    return actions.execute(row["id"], answer, lambda *_: None, lambda: False)


def test_course_work_keeps_only_scoped_operation_receipts(project, lesson_setup, session):
    client, path, actions = project
    tutor, _, plan, *_ = lesson_setup
    tutor.confirm_plan(session.token, plan.id, 1)
    links = f"/v1/works/{actions.work_id}/links"
    link = {"plan_id": str(plan.id), "plan_revision": 1, "node_key": "paths"}
    assert client.put(links, json=link).is_success
    body = {"work_id": str(actions.work_id), **link}
    root_context = f"/v1/collaboration/context/{actions.session}"
    assert client.put(root_context, json=body).status_code == 409
    threads = f"/v1/works/{actions.work_id}/threads"
    thread = client.post(threads, json={"link": link}).json()
    assert thread["session_id"] != actions.session
    actions.session = thread["session_id"]
    context = f"/v1/collaboration/context/{actions.session}"
    assert client.put(context, json={**body, "node_key": "other"}).status_code == 409
    assert client.put(context, json={**body, "plan_revision": 2}).status_code == 409
    assert client.put(context, json=body).status_code == 204
    configure(client, actions.session, "read")
    edit = WorkAction(action="edit", path="main.py", original="21", text="42")
    rejected = actions.prepare("rejected", edit)
    execute(actions, rejected, "换个方案")
    accepted = actions.prepare("accepted", edit)
    execute(actions, accepted, "仅此一次")
    terminal = actions.prepare("check", WorkAction(action="terminal", text="private command"))
    actions.claim(terminal["id"], "仅此一次")
    with actions.database.transaction() as conn:
        WorkOperations(conn, actions.actor_id).finish(
            terminal["id"], "completed", {"stdout": "private result", "exit_code": 0},
        )
    profile = f"/v1/plan-revisions/{plan.latest.id}/learning-profile"

    def dimensions():
        result = client.get(profile)
        assert result.status_code == 200
        assert "private" not in result.text and "main.py" not in result.text
        return {d["dimension"]: d["evidence"] for d in result.json()["nodes"][0]["dimensions"]}

    evidence = dimensions()
    assert not evidence["independence"]
    assert {r["receipt_id"] for r in evidence["collaboration"]} == {
        str(item["id"]) for item in (rejected, accepted, terminal)
    }
    assert len(evidence["outcome"]) == 1 and "退出码 0" in evidence["outcome"][0]["detail"]
    delayed = actions.prepare("later", edit.model_copy(update={"original": "42", "text": "7"}))
    assert client.request("DELETE", links, json=link).is_success
    with pytest.raises(BusinessError, match="节点关联|协作范围"):
        execute(actions, delayed, "仅此一次")
    assert (path / "main.py").read_text() == "value = 42\n"
    assert not dimensions()["collaboration"]
    assert client.put(links, json=link).is_success
    assert client.put(context, json=body).status_code == 409
    assert client.post(threads, json={"link": link}).json()["session_id"] != actions.session


@pytest.mark.parametrize("access", ["read", "work", "extended"])
@pytest.mark.parametrize("approval", ["ask", "existing"])
def test_real_file_admission_and_replay_after_interrupted_summary(project, access, approval):
    client, path, actions = project
    configure(client, actions.session, access, approval)
    edit = WorkAction(action="edit", path="main.py", original="21", text="42")
    if access == "read" and approval == "existing":
        with pytest.raises(BusinessError, match="已有权限"):
            actions.prepare("edit", edit)
        assert (path / "main.py").read_text() == "value = 21\n"
        return
    turn = DialogueTurn.start(actions.database, "test", actions.session, actions.turn, "chat")
    first = turn.dispatch("fixture", "fixture", ["local_work"], "high")
    turn.complete(first, {}, "tool_calls", 0.1)
    row = actions.prepare("edit", edit)
    assert bool(row["scope"]["permission"]) == (access == "read")
    result = execute(actions, row, "仅此一次" if access == "read" else None)
    assert (path / "main.py").read_text() == "value = 42\n"
    turn.dispatch("fixture", "fixture", ["local_work"], "high")
    turn.finish("failed")
    with pytest.raises(BusinessError, match="核对"):
        turn.dispatch("fixture", "fixture", ["local_work"], "high")
    (path / "main.py").write_text("later edit")
    receipt = client.get(f"/v1/host/operations/{row['id']}").json()
    assert receipt["status"] == "completed" and receipt["result"] == result
    assert execute(actions, actions.prepare("edit", edit)) == result
    assert (path / "main.py").read_text() == "later edit"
    with pytest.raises(BusinessError, match="变化"):
        actions.prepare("edit", edit.model_copy(update={"text": "90"}))


def test_recheck_approved_version_and_lifetime_on_each_effect(project):
    client, path, actions = project
    configure(client, actions.session, "read")
    edit = WorkAction(action="edit", path="main.py", original="21", text="42")
    row = actions.prepare("1", edit)
    assert execute(actions, row, "改为只分析原因")["status"] == "declined"
    assert (path / "main.py").read_text() == "value = 21\n"
    row = actions.prepare("2", edit)
    (path / "main.py").write_text("value = 21 * 2\n")
    with pytest.raises(BusinessError, match="更新"):
        execute(actions, row, "本次会话允许")
    grants = f"/v1/host/works/{actions.work_id}/permissions"
    assert client.get(grants, params={"session_id": actions.session}).json() == []
    row = actions.prepare("3", edit)
    execute(actions, row, "本次会话允许")
    reverse = edit.model_copy(update={"original": "42", "text": "21"})
    row = actions.prepare("4", reverse)
    assert row["scope"]["permission"] is None
    with actions.database.transaction() as connection:
        controls = Collaboration(connection, actions.actor_id)
        controls.end(actions.session, row["generation"])
    with pytest.raises(BusinessError, match="改变"):
        execute(actions, row)
    configure(client, actions.session, "read")
    row = actions.prepare("5", reverse)
    assert row["scope"]["permission"]
    execute(actions, row, "此作品始终允许")
    with actions.database.transaction() as connection:
        Collaboration(connection, actions.actor_id).end(actions.session, row["generation"])
    configure(client, actions.session, "read", "existing")
    row = actions.prepare("6", edit)
    grant, = client.get(grants, params={"session_id": actions.session}).json()
    assert grant["lifetime"] == "work"
    assert client.delete(f"{grants}/{grant['id']}").status_code == 204
    with pytest.raises(BusinessError, match="撤销"):
        execute(actions, row)
    assert (path / "main.py").read_text() == "value = 21 * 2\n"


def test_model_context_and_search_exclude_private_configuration(project):
    _, _, actions = project
    for action in [WorkAction(action="tree"), WorkAction(action="search", text="offline-only")]:
        result = execute(actions, actions.prepare(action.action, action))
        assert ".env" not in str(result) and "offline-only" not in str(result)
    read = actions.prepare("read", WorkAction(action="read", path=".env"))
    assert execute(actions, read)["outcome"] == "failed"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows AppContainer required")
def test_running_grant_revocation_and_operation_cancellation(project):
    _, _, actions = project
    command = WorkAction(action="terminal", text="'started'\nStart-Sleep 20", timeout=30)
    row = actions.prepare("terminal", command)

    def revoke(channel, text):
        if channel == "stdout" and "started" in text:
            with actions.database.transaction() as conn:
                records = WorkOperations(conn, actions.actor_id)
                grant, = records.grants(actions.work_id, row["generation"])
                records.revoke(actions.work_id, grant.id)

    result = actions.execute(row["id"], "本次会话允许", revoke, lambda: False)
    assert result["outcome"] == "cancelled" and "started" in result["stdout"]
    with actions.database.transaction() as connection:
        records = WorkOperations(connection, actions.actor_id)
        assert not records.grants(actions.work_id, row["generation"])
    second = actions.prepare("cancel", WorkAction(action="terminal", text="Get-Date"))
    with actions.database.transaction() as connection:
        WorkOperations(connection, actions.actor_id).cancel(second["id"])
    assert execute(actions, second)["status"] == "cancelled"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows AppContainer required")
def test_changed_command_inputs_never_execute_or_issue_reusable_grants(project, monkeypatch):
    from leornian.modules.execution import host_process

    _, path, actions = project
    script = path / "task.ps1"
    script.write_text("'before' | Set-Content marker.txt")
    command = WorkAction(action="terminal", text="& ./task.ps1")
    pending = actions.prepare("script", command)
    script.write_text("'after!' | Set-Content marker.txt")
    result = execute(actions, pending, "此作品始终允许")
    assert result["outcome"] == "failed" and "工程输入已变化" in result["message"]
    assert not (path / "marker.txt").exists()
    with actions.database.transaction(snapshot=True) as conn:
        records = WorkOperations(conn, actions.actor_id)
        assert not records.grants(actions.work_id, pending["generation"])
    confirmed = actions.prepare("changed", command)
    assert confirmed["scope"]["permission"]
    (path / ".env").write_text("not an input")
    assert execute(actions, confirmed, "本次会话允许")["outcome"] == "completed"
    assert (path / "marker.txt").read_text().strip() == "after!"
    monkeypatch.setattr(host_process, "terminal_input_version", lambda root: pytest.fail(
        "an existing grant should reuse the normal single snapshot read",
    ))
    reused = actions.prepare("reuse", command)
    assert not reused["scope"]["permission"]
    assert execute(actions, reused)["outcome"] == "completed"


def test_interrupted_terminal_never_repeats_an_unconfirmed_effect(project):
    _, _, actions = project
    command = WorkAction(action="terminal", text="Get-Date")
    operation = actions.prepare("start", command)
    actions.claim(operation["id"], "仅此一次")
    with actions.database.transaction() as conn:
        operations = WorkOperations(conn, actions.actor_id)
        WorkOperations(conn, uuid4()).recover_terminal_turn(actions.session, actions.turn)
        assert operations.receipt(operation["id"]).status == "running"
        operations.recover_terminal_turn(actions.session, actions.turn)
        operations.recover_terminal_turn(actions.session, actions.turn)
        receipt = operations.receipt(operation["id"])
        assert receipt.status == "unknown" and receipt.finished_at
    with pytest.raises(BusinessError, match="核对"):
        execute(actions, actions.prepare("start", command))
    with pytest.raises(BusinessError, match="核对"):
        replace(actions, turn=str(uuid4())).prepare("new-call", command)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows AppContainer required")
def test_extended_command_input_needs_approval_and_tracks_its_directory(project):
    client, path, actions = project
    folder = path.parent / "资料"
    folder.mkdir()
    (folder / "config.txt").write_text("fee=42")
    command = WorkAction(action="terminal", text="Get-Content Extra1:\\config.txt",
                         paths=[folder.as_posix()], timeout=30)
    configure(client, actions.session, "extended", "existing")
    with pytest.raises(BusinessError, match="已有权限"):
        actions.prepare("without-grant", command)
    configure(client, actions.session, "extended")
    first = actions.prepare("read-input", command)
    assert first["scope"]["permission"][0] == "terminal_inputs"
    result = execute(actions, first, "此作品始终允许")
    assert result["outcome"] == "completed" and result["stdout"].strip() == "fee=42"
    configure(client, actions.session, "extended", "existing")
    next_read = actions.prepare("read-again", command)
    assert next_read["scope"]["permission"] is None
    folder.rename(path.parent / "原目录")
    folder.mkdir()
    (folder / "config.txt").write_text("other project")
    with pytest.raises(BusinessError, match="已更换"):
        execute(actions, next_read)
    assert (folder / "config.txt").read_text() == "other project"


def test_git_uses_selected_files_and_preserves_other_staged_work(project):
    client, path, actions = project

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=path, text=True).strip()

    init = WorkAction(action="git_init")
    assert not execute(actions, actions.prepare("init", init), "仅此一次")["existing"]
    assert execute(actions, actions.prepare("reuse", init), "仅此一次")["existing"]
    git("config", "--local", "user.name", "Test learner")
    git("config", "--local", "user.email", "test@example.invalid")
    (path / "pending.txt").write_text("unrelated")
    git("add", "--", "pending.txt")
    commit = WorkAction(action="git_commit", text="Implement ledger", paths=["main.py"])
    row = actions.prepare("save", commit)
    result = execute(actions, row, "仅此一次")
    assert result["commit"] == git("rev-parse", "HEAD")
    assert git("ls-tree", "--name-only", "HEAD") == "main.py"
    assert git("diff", "--cached", "--name-only") == "pending.txt"
    assert execute(actions, actions.prepare("save", commit)) == result
    assert git("rev-list", "--count", "HEAD") == "1"
    (path / "main.py").write_text("value = 22\n")
    diff = execute(actions, actions.prepare("diff", WorkAction(action="git_diff")))
    assert "+value = 22" in diff["output"]
    history = execute(actions, actions.prepare("log", WorkAction(action="git_history")))
    assert "Implement ledger" in history["output"]
    base = f"/v1/host/works/{actions.work_id}"
    revisions = {
        name: client.get(base + "/file", params={"path": name}).json()["revision"]
        for name in ("main.py", "pending.txt")
    }
    publish = {
        "title": "Ledger", "content": "Selected files", "expected_revision": 0,
        "parent_version_id": None, "local_revisions": revisions,
    }
    request = {"json": publish, "headers": {"Idempotency-Key": str(uuid4())}}
    url = f"/v1/works/{actions.work_id}/versions"
    snapshot = client.post(url, **request).json()
    assert snapshot["git_commit"] == result["commit"]
    assert set(snapshot["git_changes"]) == set(revisions)
    assert snapshot["local_files"]["main.py"].encode() == (path / "main.py").read_bytes()
    git("add", "--", "main.py")
    git("commit", "-m", "Save both changes")
    assert client.post(url, **request).json() == snapshot
    assert client.get(url + "/" + snapshot["id"]).json() == snapshot
    git("add", "--force", "--", ".env")
    git("commit", "-m", "Test private fixture")
    (path / ".env").write_text("must never be sent")
    (path / "main.py").write_text("value = 23\n")
    diff = execute(actions, actions.prepare("next-diff", WorkAction(action="git_diff")))
    assert "+value = 23" in diff["output"]
    assert ".env" not in diff["output"] and "must never be sent" not in diff["output"]


def test_remote_git_requires_permission_and_decline_preserves_both_repositories(project):
    client, path, actions = project
    remote = path.parent / "remote.git"
    subprocess.run(["git", "init", "--bare", "--quiet", str(remote)], check=True)
    subprocess.run(["git", "init", "--quiet", str(path)], check=True)
    subprocess.run(["git", "remote", "add", "origin", str(remote)], cwd=path, check=True)
    subprocess.run(["git", "add", "main.py"], cwd=path, check=True)
    subprocess.run(
        ["git", "-c", "user.name=Student", "-c", "user.email=student@example.invalid",
         "-c", "commit.gpgsign=false", "commit", "-qm", "First exercise"], cwd=path, check=True,
    )
    command = WorkAction(action="terminal", text="git push origin HEAD:main", network=True)
    configure(client, actions.session, "extended", "existing")
    with pytest.raises(BusinessError, match="已有权限"):
        actions.prepare("blocked", command)
    configure(client, actions.session, "extended", "ask")
    row = actions.prepare("ask", command)
    assert row["scope"]["permission"] == ["network", command.text]
    assert execute(actions, row, "拒绝")["status"] == "declined"
    assert subprocess.check_output(["git", "for-each-ref"], cwd=remote) == b""
    status = subprocess.check_output(["git", "status", "--porcelain", "--", "main.py"], cwd=path)
    assert status == b""
    assert subprocess.check_output(["git", "rev-list", "--count", "HEAD"], cwd=path).strip() == b"1"
    remote_info = WorkAction(action="git_remote_branches", path="origin")
    first = actions.prepare("inspect", remote_info)
    assert first["scope"]["permission"] == ["git_remote_branches", str(remote)]
    subprocess.run(["git", "remote", "set-url", "origin", str(path)], cwd=path, check=True)
    with pytest.raises(BusinessError, match="已更新"):
        execute(actions, first, "仅此一次")
    subprocess.run(["git", "remote", "set-url", "origin", str(remote)], cwd=path, check=True)
    approved = actions.prepare("inspect-again", remote_info)
    assert execute(actions, approved, "仅此一次") == {"output": ""}
    assert subprocess.check_output(["git", "for-each-ref"], cwd=remote) == b""
    commit = WorkAction(action="git_commit", paths=["main.py"], text="Save changes")
    waiting = actions.prepare("before-switch", commit)
    branch = WorkAction(action="git_new_branch", path="practice/discount")
    created = execute(actions, actions.prepare("branch", branch), "仅此一次")
    assert created["branch"] == "practice/discount"
    branches = execute(actions, actions.prepare("list", WorkAction(action="git_branches")))
    assert "* practice/discount" in branches["output"]
    with pytest.raises(BusinessError, match="已更新"):
        execute(actions, waiting, "仅此一次")


def test_changing_device_owner_prevents_pending_access_and_preserves_files(project, workflow):
    import json
    from pathlib import Path

    client, path, actions = project
    configure(client, actions.session, "read")
    edit = WorkAction(action="edit", path="main.py", original="21", text="42")
    row = actions.prepare("before-switch", edit)
    second = workflow.create_session("Other learner")
    owner = Path(actions.settings.workspace_owner_file)
    first = owner.read_bytes()
    owner.write_text(json.dumps({"actor": str(second.actor.id)}), encoding="utf8")
    endpoint = f"/v1/host/works/{actions.work_id}/file?path=main.py"
    assert not client.get(endpoint).is_success
    foreign = {"Authorization": "Bearer " + second.token}
    assert client.get(endpoint, headers=foreign).status_code == 404
    with pytest.raises(BusinessError, match="所有者"):
        execute(actions, row, "仅此一次")
    owner.write_bytes(first)
    assert client.get(endpoint).json()["content"].splitlines() == ["value = 21"]
    assert client.delete(f"/v1/host/works/{actions.work_id}").status_code == 204
    assert not client.get(endpoint).is_success
    assert (path / "main.py").read_text() == "value = 21\n"


def test_open_in_original_chat_and_revoke_history_without_replaying_private_tools(project):
    client, path, actions = project
    sid = uuid4().hex
    chat = replace(actions, session=sid, work_id=None)
    opened = execute(chat, chat.prepare("open", WorkAction(action="open", path=str(path))),
                     "仅此一次")
    assert opened["work_id"] == str(actions.work_id)
    with actions.database.transaction() as conn:
        assert Collaboration(conn, actions.actor_id).context(sid).work_id == actions.work_id
    assert client.delete(f"/v1/host/works/{actions.work_id}").status_code == 204
    with actions.database.transaction() as conn:
        assert Collaboration(conn, actions.actor_id).context(sid) is None
    context = SimpleNamespace(
        runtime=SimpleNamespace(model_history=[
            {"role": "user", "content": WORK_DATA + "{}", "_context_snapshot": "leornian.work"},
            {"role": "tool", "name": "local_work", "content": "private text"},
        ], previous_model_turn={"messages": ["old"]}),
        conversation_history=[{"role": "assistant", "content": "old answer"}],
        metadata={"conversation_summary": "protected", "conversation_context_text": "old"},
    )
    scope_work_history(context, None)
    assert context.runtime.model_history == [] and context.runtime.previous_model_turn is None
    assert not context.conversation_history and not any(context.metadata.values())


def test_picker_binds_a_single_unchanged_location_to_the_pending_message(project):
    client, path, actions = project
    chat = replace(actions, session=uuid4().hex, work_id=None)
    operation = chat.prepare("pick", WorkAction(action="open"))
    endpoint = f"/v1/host/operations/{operation['id']}/selection"
    choice = {"path": str(path / "main.py")}
    assert not client.put(endpoint, json=choice).is_success
    wait = UserWait(chat.database, chat.actor_id, chat.session, chat.turn, "pick")
    wait.start(chat.turn, "approval", {"operation": str(operation["id"])})
    with pytest.raises(BusinessError, match="选择作品"):
        execute(chat, operation, "仅此一次")
    assert not client.put(endpoint, json={"path": str(path / ".env")}).is_success
    assert client.put(endpoint, json=choice).status_code == 204
    assert client.put(endpoint, json=choice).status_code == 204
    assert not client.put(endpoint, json={"path": str(path)}).is_success
    (path / "main.py").rename(path / "original.py")
    (path / "main.py").write_text("changed\n")
    with pytest.raises(BusinessError, match="被替换"):
        execute(chat, operation, "仅此一次")
    wait.answer({"text": "拒绝"})
    assert not client.put(endpoint, json=choice).is_success
    assert execute(chat, operation, "拒绝")["status"] == "declined"
    with chat.database.transaction() as conn:
        assert Collaboration(conn, chat.actor_id).context(chat.session) is None


def test_explicit_locations_do_not_follow_an_object_replaced_while_waiting(project):
    client, root, actions = project
    chat = replace(actions, session=uuid4().hex, work_id=None)
    file = root / "main.py"
    opened = chat.prepare("open", WorkAction(action="open", path=str(file)))
    file.write_text("externally changed\n")
    with pytest.raises(BusinessError, match="重新核对"):
        execute(chat, opened, "仅此一次")
    created = chat.prepare("create", WorkAction(action="create", path=str(root / "nested")))
    old = root.rename(root.parent / "old")
    root.mkdir()
    with pytest.raises(BusinessError, match="重新核对"):
        execute(chat, created, "仅此一次")
    assert not (root / "nested").exists() and not (old / "nested").exists()
    assert len(client.get("/v1/works").json()) == 1


def test_selective_read_checks_revision_and_reuses_a_small_delta(project, session):
    import json

    client, path, actions = project
    with actions.database.transaction() as conn:
        config = UserModels(conn, actions.settings).resolve_chat(session.actor, actions.binding)

    def bind(text):
        (path / "main.py").write_text(text)
        file = client.get(f"/v1/host/works/{actions.work_id}/file?path=main.py").json()
        response = client.put(f"/v1/collaboration/context/{actions.session}", json={
            "work_id": str(actions.work_id), "path": "main.py", "revision": file["revision"],
        })
        assert response.status_code == 204
        return WorkTurn.prepare(
            actions.database, actions.settings, actions.session, model=config.model_name,
            base_url=config.model_base_url, api_key=config.model_api_key,
        )

    original = "x = 1\n" * 200 + "value = 21\n"
    first = bind(original)
    second = bind(original.replace("21", "42"))
    update = second.snapshots(first.facts)["leornian.work"]
    data = json.loads(update.removeprefix(WORK_DATA))
    assert "excerpt" not in data
    assert data["delta"]["insert"] == "42" and data["delta"]["delete_chars"] == 2
    assert second.snapshots(data)["leornian.work"] == update
    (path / "main.py").write_text("changed by the learner")
    with actions.database.transaction() as conn, pytest.raises(BusinessError, match="文件已更新"):
        second.verify(conn)
