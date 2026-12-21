"""Recover a durable decision at a clean application startup, using the original stream."""

import asyncio
import json
from uuid import uuid4

import pytest
from test_web_browser import workspace_home as workspace_home
from test_work_browser import scripted_provider
from test_work_operations import configure, execute
from test_work_operations import project as project
from test_workspace_models import saved_provider as saved_provider

from leornian.agent_runtime.dialogue import DialogueTurn
from leornian.agent_runtime.user_waits import UserWait
from leornian.bootstrap.work_actions import approval_card
from leornian.bootstrap.work_context import WorkTurn
from leornian.entrypoints.workspace_api import workspace_key
from leornian.modules.execution.work_operations import WorkAction
from leornian.platform.models import UserModels
from leornian.shared_kernel.errors import BusinessError


def test_batch_receipt_rechecks_the_call_and_permission_before_resuming(project):
    client, _, actions = project
    configure(client, actions.session, "read")
    row = actions.prepare("first", WorkAction(
        action="edit", path="main.py", original="21", text="42",
    ))
    execute(actions, row, "此作品始终允许")
    with pytest.raises(BusinessError, match="范围"):
        actions.recorded(row["id"], "other")
    receipt = actions.recorded(row["id"], "first")
    assert receipt == {"operation_id": str(row["id"]), "action": "edit", "status": "completed"}
    path = f"/v1/host/works/{actions.work_id}/permissions"
    grant, = client.get(path, params={"session_id": actions.session}).json()
    assert client.delete(f"{path}/{grant['id']}").status_code == 204
    with pytest.raises(BusinessError, match="范围"):
        actions.recorded(row["id"], "first")


def test_declining_one_edit_stops_the_remaining_batch(project, monkeypatch):
    client, path, actions = project
    configure(client, actions.session, "read")
    steps = [
        {"action": "read", "path": "main.py"},
        {"action": "edit", "path": "main.py", "original": "21", "text": "42"},
        {"action": "write", "path": "other.py", "text": "value = 91"},
    ]
    calls = scripted_provider(monkeypatch, [steps, "已保留原件。"])
    client.headers["X-Leornian-Workspace"] = workspace_key(actions.settings.workspace_home).decode()
    question = None
    with client, client.websocket_connect("/ws") as socket:
        socket.send_json({
            "type": "start_turn", "protocol_version": "2.0", "session_id": actions.session,
            "client_submission_id": str(uuid4()), "content": "先读取，然后帮我修改。", "tools": [],
        })
        while True:
            event = socket.receive_json()
            if event["type"] == "wait_for_input":
                assert question is None
                question = event["metadata"]["ask_user"]["questions"][0]["id"]
                with actions.database.transaction(snapshot=True) as conn:
                    pending = conn.execute(
                        "SELECT request FROM runtime.user_waits WHERE actor_id=%s AND turn_key=%s",
                        (actions.actor_id, event["turn_id"]),
                    ).fetchone()["request"]
                batch = pending["batch"]
                assert len(batch) == 3 and batch[0]["operation"]
                assert "value = 21" not in str(batch)
                socket.send_json({
                    "type": "submit_user_reply", "protocol_version": "2.0",
                    "turn_id": event["turn_id"], "command_id": str(uuid4()),
                    "answers": [{"questionId": question, "text": "拒绝"}],
                })
            if event["type"] == "done":
                assert event["metadata"]["status"] == "completed"
                break
            assert event["type"] not in {"error", "protocol_error"}
    assert question and len(calls) == 2
    tools = [item for item in calls[-1] if item["role"] == "tool"]
    assert [item["tool_call_id"] for item in tools] == [entry["id"] for entry in batch]
    assert json.loads(tools[1]["content"])["status"] == "declined"
    assert json.loads(tools[2]["content"]) == {"status": "not_executed", "executed": False}
    assert (path / "main.py").read_text() == "value = 21\n"
    assert not (path / "other.py").exists()


@pytest.mark.parametrize("phase", ["waiting", "completed", "running"])
def test_durable_approval_uses_saved_native_turn_after_worker_loss(
    project, session, monkeypatch, phase,
):
    from deeptutor.multi_user.models import LOCAL_ADMIN_ID
    from deeptutor.services.session import get_session_store

    client, path, actions = project
    configure(client, actions.session, "read")
    store = get_session_store()
    sid, turn = actions.session, actions.turn
    with actions.database.transaction() as connection:
        models = UserModels(connection, actions.settings)
        config = models.resolve_chat(session.actor, actions.binding)
    work = WorkTurn.prepare(
        actions.database, actions.settings, sid, model=config.model_name,
        base_url=config.model_base_url, api_key=config.model_api_key,
    )
    dialogue = DialogueTurn.start(actions.database, LOCAL_ADMIN_ID, sid, turn, "chat")
    initial = dialogue.dispatch("fixture", config.model_name, ["local_work"], "high")
    dialogue.complete(initial, {}, "tool_calls", 0.1)
    read = actions.prepare("inspect", WorkAction(action="read", path="main.py"))
    assert "value = 21" in str(execute(actions, read))
    request = actions.prepare("change", WorkAction(
        action="edit", path="main.py", original="21", text="42",
    ))
    card = approval_card(request)
    wait = UserWait(actions.database, session.actor.id, sid, turn, "change")
    wait.start(turn, "approval", {
        "ask_user": card, "operation": str(request["id"]),
        "batch": [
            {"id": "inspect", "operation": str(read["id"])},
            {"id": "change"}, {"id": "unstarted"},
        ],
        "continuation": {
            "language": "zh", "model": config.model_name, "binding": work.binding,
            "work": work.context.model_dump(mode="json"), "tools": [],
            "llm_selection": {}, "rounds": 1, "scope": "chat",
        },
    })

    async def seed():
        await store.begin_turn(sid, "chat", turn_id=turn, fencing_token=99)
        await store.add_message(sid, "user", "把 21 改成 42", metadata={"turn_id": turn})
        await store.append_events(turn, [
            {"type": "content", "content": "请确认。", "metadata": {}},
            {"type": "wait_for_input", "content": "批准操作",
             "metadata": {"ask_user": card, "tool_call_id": "change"}},
        ])
        assert await store.transition_turn(turn, "waiting_input")
        if phase != "waiting":
            assert await store.transition_turn(turn, "running", expected_status="waiting_input")
    asyncio.run(seed())
    if phase != "waiting":
        wait.answer({"answers": [{"questionId": str(request["id"]), "text": "仅此一次"}]})
        if phase == "completed":
            execute(actions, request, "仅此一次")
        else:
            actions.claim(request["id"], "仅此一次")
    calls = scripted_provider(monkeypatch, ["已保存。"])
    client.headers["X-Leornian-Workspace"] = workspace_key(actions.settings.workspace_home).decode()
    with client:
        async def finish():
            from deeptutor.app.container import get_application_container

            from leornian.entrypoints.workspace_resume import restore_waits

            container = get_application_container()
            await restore_waits(container, actions.database, actions.settings)
            assert not calls
            if phase != "waiting":
                return await store.get_turn_events(turn)
            command = str(uuid4())
            for _ in range(2):
                assert await container.turns.submit_user_reply(
                    turn, answers=[{"questionId": str(request["id"]), "text": "仅此一次"}],
                    command_id=command,
                )
            return [item async for item in container.turns.subscribe_turn(turn, after_seq=2)]

        events = client.portal.call(asyncio.wait_for, finish(), 90)
        if phase != "waiting":
            expected = "completed" if phase == "completed" else "unknown"
            results = [event["metadata"] for event in events if event["type"] == "tool_result"]
            assert len(results) == 1
            assert results[0]["operation_id"] == str(request["id"])
            assert results[0]["tool_metadata"]["work_result"]["status"] == expected
            assert wait.pending()["status"] == "resolved"
            assert (path / "main.py").read_text() == (
                "value = 42\n" if phase == "completed" else "value = 21\n"
            )
            return
        assert events[-1]["type"] == "done"
        assert events[-1]["metadata"]["status"] == "completed"
        assert all(item["turn_id"] == turn for item in events)
        assert len(calls) == 1
        tools = [item for item in calls[0] if item["role"] == "tool"]
        assert [item["tool_call_id"] for item in tools] == ["inspect", "change", "unstarted"]
        assert json.loads(tools[0]["content"])["status"] == "completed"
        assert "value = 21" not in tools[0]["content"]
        assert json.loads(tools[-1]["content"])["executed"] is False
        assert sum(message["content"] == "把 21 改成 42" for message in calls[0]) <= 1
        assert wait.pending()["status"] == "resolved"
        messages = client.portal.call(store.get_messages, sid)
        assert [message["role"] for message in messages] == ["user", "assistant"]
        assert messages[-1]["content"] == "请确认。已保存。"
        assert (path / "main.py").read_text() == "value = 42\n"
