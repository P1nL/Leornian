"""Recover a durable decision at a clean application startup, using the original stream."""

import asyncio
from uuid import uuid4

from test_web_browser import workspace_home as workspace_home
from test_work_browser import scripted_provider
from test_work_operations import configure
from test_work_operations import project as project
from test_workspace_models import saved_provider as saved_provider

from leornian.agent_runtime.dialogue import DialogueTurn
from leornian.agent_runtime.user_waits import UserWait
from leornian.bootstrap.work_actions import approval_card
from leornian.bootstrap.work_context import WorkTurn
from leornian.entrypoints.workspace_api import workspace_key
from leornian.modules.execution.work_operations import WorkAction
from leornian.platform.models import UserModels


def test_durable_approval_uses_saved_native_turn_after_worker_loss(
    project, session, monkeypatch,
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
    request = actions.prepare("change", WorkAction(
        action="edit", path="main.py", original="21", text="42",
    ))
    card = approval_card(request)
    wait = UserWait(actions.database, session.actor.id, sid, turn, "change")
    wait.start(turn, "approval", {
        "ask_user": card, "operation": str(request["id"]), "continuation": {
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
    asyncio.run(seed())
    calls = scripted_provider(monkeypatch, ["已保存。"])
    client.headers["X-Leornian-Workspace"] = workspace_key(actions.settings.workspace_home).decode()
    with client:
        async def finish():
            from deeptutor.app.container import get_application_container

            from leornian.entrypoints.workspace_resume import restore_waits

            container = get_application_container()
            await restore_waits(container, actions.database, actions.settings)
            assert not calls
            command = str(uuid4())
            for _ in range(2):
                assert await container.turns.submit_user_reply(
                    turn, answers=[{"questionId": str(request["id"]), "text": "仅此一次"}],
                    command_id=command,
                )
            return [item async for item in container.turns.subscribe_turn(turn, after_seq=2)]

        events = client.portal.call(asyncio.wait_for, finish(), 90)
        assert events[-1]["type"] == "done"
        assert events[-1]["metadata"]["status"] == "completed"
        assert all(item["turn_id"] == turn for item in events)
        assert len(calls) == 1
        assert sum(message["content"] == "把 21 改成 42" for message in calls[0]) <= 1
        assert wait.pending()["status"] == "resolved"
        messages = client.portal.call(store.get_messages, sid)
        assert [message["role"] for message in messages] == ["user", "assistant"]
        assert messages[-1]["content"] == "请确认。已保存。"
        assert (path / "main.py").read_text() == "value = 42\n"
