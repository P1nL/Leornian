import asyncio
import json
from threading import Event
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from test_goal_flow import event_id
from test_material_lifecycle import material_setup as material_setup
from test_web_browser import workspace_home as workspace_home
from test_workspace_models import saved_provider as saved_provider
from test_workspace_models import select_course_flash

from leornian.agent_runtime.dialogue import DialogueTurn
from leornian.bootstrap.dialogue import DialogueSupport
from leornian.bootstrap.material_intake import MaterialIntakeWorkflow
from leornian.bootstrap.tutor import TutorWorkflow
from leornian.entrypoints.api import create_app
from leornian.modules.knowledge.material_contracts import DocumentPermissionAction
from leornian.modules.tutor.contracts import WorkspaceOrigin
from leornian.modules.tutor.infrastructure import PgTutorStore
from leornian.modules.tutor.message_blocks import message_blocks
from leornian.modules.tutor.teaching_style import StyleInput, TeachingStyle
from leornian.platform.config import Settings
from leornian.platform.models import UserModels
from leornian.shared_kernel.errors import BusinessError


def test_stream_dispatch_is_once_per_round_and_interruption_stays_unknown(database):
    session, turn = str(uuid4()), str(uuid4())
    current = DialogueTurn.start(database, "local", session, turn, "chat")
    first = current.dispatch("fixture", "test-model", [], "high")
    current.complete(first, {"prompt_tokens": 4}, "tool_calls", 0.1)
    second = current.dispatch("fixture", "test-model", ["exec"], "high")
    with pytest.raises(BusinessError, match="核对"):
        current.dispatch("fixture", "test-model", [], "high")
    current.finish("cancelled")
    with pytest.raises(BusinessError, match="执行记录"):
        DialogueTurn.start(database, "local", session, turn, "chat")
    with database.transaction(snapshot=True) as conn:
        row = conn.execute(
            "SELECT t.status,c.status AS call_status FROM runtime.dialogue_turns t "
            "JOIN runtime.external_calls c ON t.id=c.dialogue_id WHERE c.id=%s", (second,),
        ).fetchone()
    assert row == {"status": "blocked_unknown", "call_status": "unknown"}


def test_recovery_reconciles_only_the_terminal_workspace_turn(database, workspace_home):
    from deeptutor.multi_user.models import LOCAL_ADMIN_ID
    from deeptutor.services.session import get_session_store

    from leornian.entrypoints.workspace_dialogue import reconcile_dialogues

    async def interrupt():
        store = get_session_store()
        session, turn = str(uuid4()), str(uuid4())
        await store.create_session(session_id=session)
        await store.begin_turn(session, "chat", turn_id=turn)
        current = DialogueTurn.start(database, LOCAL_ADMIN_ID, session, turn, "chat")
        current.dispatch("fixture", "model", [], "high")
        other = DialogueTurn.start(database, LOCAL_ADMIN_ID, "another", turn, "chat")
        await reconcile_dialogues(database)
        assert current.id in {row["id"] for row in DialogueTurn.running(database, LOCAL_ADMIN_ID)}
        assert await store.transition_turn(turn, "failed")
        await reconcile_dialogues(database)
        await reconcile_dialogues(database)
        with database.transaction(snapshot=True) as conn:
            assert conn.execute(
                "SELECT t.status,c.status AS call_status FROM runtime.dialogue_turns t "
                "JOIN runtime.external_calls c ON t.id=c.dialogue_id WHERE t.id=%s", (current.id,),
            ).fetchall() == [{"status": "blocked_unknown", "call_status": "unknown"}]
        assert other.id in {row["id"] for row in DialogueTurn.running(database, LOCAL_ADMIN_ID)}
        other.finish("cancelled")

    asyncio.run(interrupt())


def test_workspace_stop_and_stream_resume_do_not_redispatch(database, saved_provider, monkeypatch):
    from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
    from deeptutor.services.session import get_session_store

    from leornian.entrypoints.workspace_api import workspace_key

    client, catalog, settings = saved_provider
    catalog.update(select_course_flash)
    client.headers["X-Leornian-Workspace"] = workspace_key(settings.workspace_home).decode()
    sid = str(uuid4())
    asyncio.run(get_session_store().create_session(title="取消与重连", session_id=sid))
    started = Event()
    calls = []

    async def provider(**kwargs):
        calls.append(kwargs["model"])
        started.set()
        await asyncio.wait_for(asyncio.Event().wait(), timeout=10)

    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=provider)))
    monkeypatch.setattr(AgenticChatPipeline, "_build_openai_client", lambda self: fake)
    with client, client.websocket_connect("/ws") as socket:
        socket.send_json({
            "type": "start_turn", "protocol_version": "2.0", "session_id": sid,
            "client_submission_id": str(uuid4()), "content": "讲讲切片", "tools": [],
        })
        assert started.wait(timeout=8)
        turn = socket.receive_json()["turn_id"]
        socket.send_json({
            "type": "cancel_turn", "protocol_version": "2.0", "turn_id": turn,
            "command_id": str(uuid4()),
        })
        while True:
            result = socket.receive_json()
            if result["type"] == "command_ack":
                assert result["accepted"]
                break
        with client.websocket_connect("/ws") as replay:
            replay.send_json({"type": "resume_from", "protocol_version": "2.0",
                              "turn_id": turn, "seq": 0})
            while True:
                result = replay.receive_json()
                if result["type"] == "done":
                    assert result["metadata"]["status"] == "cancelled"
                    break
    assert len(calls) == 1
    with database.transaction(snapshot=True) as conn:
        assert conn.execute(
            "SELECT t.status,c.status AS call_status FROM runtime.dialogue_turns t "
            "JOIN runtime.external_calls c ON c.dialogue_id=t.id "
            "WHERE t.session_key=%s AND t.turn_key=%s", (sid, turn),
        ).fetchall() == [{"status": "blocked_unknown", "call_status": "unknown"}]


def test_opening_workspace_reads_suggestions_without_inference(saved_provider, monkeypatch):
    from deeptutor.services import chat_hints, mastery_hints, reading_hints, suggestions
    from deeptutor.services.session import get_session_store
    from deeptutor.services.settings.starter_settings import save_starter_settings

    from leornian.entrypoints.workspace_api import workspace_key

    client, _, settings = saved_provider
    client.headers["X-Leornian-Workspace"] = workspace_key(settings.workspace_home).decode()
    sid = uuid4().hex

    async def seed():
        store = get_session_store()
        await store.create_session(session_id=sid)
        await store.add_message(sid, "user", "计算均值")
        await store.add_message(sid, "assistant", "应该除以几？")

    def unexpected(*args, **kwargs):
        pytest.fail("Navigation initiated model generation")

    monkeypatch.setattr(suggestions, "_schedule_probe", unexpected)
    monkeypatch.setattr("leornian.entrypoints.workspace_suggestions.request_starter", unexpected)
    monkeypatch.setattr(chat_hints, "_call_llm", unexpected)
    monkeypatch.setattr(reading_hints, "_call_llm", unexpected)
    monkeypatch.setattr(mastery_hints, "_generate", unexpected)
    # The session store, requests and background services share one application loop.
    with client:
        client.portal.call(seed)
        starters = client.get("/api/dashboard/suggestions")
        assert starters.status_code == 200 and starters.json()["stale"] is False
        hint = client.get(f"/api/sessions/{sid}/ask-hint")
        assert hint.status_code == 200 and hint.json()["hint"]
        monkeypatch.setattr(reading_hints, "_response_language", lambda: "zh")
        reading = "/api/reading/workspaces/book/ask-hint?selection=fragment"
        mastery = "/api/mastery-paths/topics/iteration/ask-hint"
        assert client.get(reading).json()["hint"] == "这段话的依据是什么？"
        assert client.get(mastery).json()["hint"] == "可以换个例子解释吗？"
        monkeypatch.setattr(reading_hints, "_response_language", lambda: "en")
        assert client.get(reading).json()["hint"] == "What supports this passage?"
        save_starter_settings({"ask_hint_enabled": False})
        assert client.get(reading).json()["hint"] == client.get(mastery).json()["hint"] == ""


def test_starter_refresh_only_uses_owned_titles_and_preserves_unknown(
    database, session, saved_provider, monkeypatch,
):
    from deeptutor.multi_user.models import LOCAL_ADMIN_ID
    from deeptutor.services import suggestions
    from deeptutor.services.session import get_session_store

    from leornian.agent_runtime.gateway import ChatCompletionsGateway, Receipt
    from leornian.entrypoints.workspace_api import workspace_key

    client, catalog, settings = saved_provider
    client.headers["X-Leornian-Workspace"] = workspace_key(settings.workspace_home).decode()
    sid = uuid4().hex

    async def seed():
        store = get_session_store()
        await store.create_session(session_id=sid, title="Iteration")
        await store.add_message(sid, "user", "private chat body")
        await store.create_session(session_id=uuid4().hex, title="unrelated title")

    asyncio.run(seed())
    turn = DialogueTurn.start(database, LOCAL_ADMIN_ID, sid, uuid4().hex, "chat")
    call = turn.dispatch("fixture", "owned", [], "high",
                         check_context=lambda _: {"work_actor_id": str(session.actor.id)})
    turn.complete(call, {}, "stop", 0.1)
    turn.finish("succeeded")
    sent = []

    def send(gateway, endpoint, request, *, policy):
        sent.append(request)
        if len(sent) == 1:
            return Receipt(http_status=401, body='{"error":{"code":"unauthorized"}}')
        if len(sent) > 2:
            raise TimeoutError
        return Receipt(http_status=200, body=json.dumps({
            "choices": [{"finish_reason": "stop", "message": {
                "role": "assistant", "content": '{"label":"Loop","prompt":"Explain loops."}',
            }}],
            "usage": {"input_tokens": 65, "output_tokens": 9},
        }))

    monkeypatch.setattr(suggestions, "_generate", lambda *_: pytest.fail("unmanaged request"))
    monkeypatch.setattr(ChatCompletionsGateway, "send", send)
    monkeypatch.setattr("leornian.agent_runtime.gateway.resolve_destination", lambda *_: "1.1.1.1")
    path = "/api/dashboard/suggestions"
    assert client.get(path).json()["status"] == "idle"
    local = client.post(path + "/refresh").json()
    assert local["status"] == "local" and not sent
    catalog.update(select_course_flash)
    headers = {"X-Starter-Revision": local["revision"]}
    refused = client.post(path + "/refresh", headers=headers).json()
    assert refused["status"] == "local" and len(sent) == 1
    headers = {"X-Starter-Revision": refused["revision"]}
    fresh = client.post(path + "/refresh", headers=headers).json()
    assert fresh["status"] == "ready" and fresh["suggestions"][0]["label"] == "Loop"
    assert client.get(path).json() == fresh
    assert client.post(path + "/refresh", headers=headers).json() == fresh
    assert len(sent) == 2
    visible = json.dumps(sent[0])
    assert "Iteration" in visible and "unrelated title" not in visible
    assert "private chat body" not in visible
    headers = {"X-Starter-Revision": fresh["revision"]}
    unknown = client.post(path + "/refresh", headers=headers).json()
    assert unknown["status"] == "unknown"
    assert client.get(path).json() == unknown
    assert client.post(path + "/refresh", headers=headers).json() == unknown
    assert len(sent) == 3
    with database.transaction(snapshot=True) as conn:
        statuses = conn.execute(
            "SELECT status,usage,http_status FROM runtime.external_calls "
            "WHERE dialogue_id=ANY(%s::uuid[]) ORDER BY dispatched_at",
            ([refused["revision"], fresh["revision"], unknown["revision"]],),
        ).fetchall()
    assert [row["status"] for row in statuses] == ["failed_known", "result_recorded", "unknown"]
    assert statuses[0]["http_status"] == 401
    assert statuses[1]["usage"]["input_tokens"] == 65
    assert statuses[1]["http_status"] == 200
    work = DialogueTurn.start(database, LOCAL_ADMIN_ID, sid, uuid4().hex, "chat")
    call = work.dispatch("fixture", "owned", [], "high", check_context=lambda _: {
        "work_actor_id": str(session.actor.id), "work_id": str(uuid4()),
    })
    work.complete(call, {}, "stop", 0.1)
    work.finish("succeeded")
    assert client.get(path).json()["status"] == "no-material"
    assert len(sent) == 3


def test_ordered_inline_content_is_local_and_typed():
    def fence(data):
        return "```leornian-ui\n" + json.dumps(data) + "\n```\n"

    first = {"v": 1, "id": "a", "title": "切片", "kind": "slice", "items": [1, 2, 3]}
    second = {"v": 1, "id": "b", "title": "函数", "kind": "quadratic",
              "coefficients": [1, -2, 0]}
    text = "开始\n" + fence(first) + "中间\n" + fence(second) + "结束"
    assert [b.kind for b in message_blocks(text)] == [
        "markdown", "slice", "markdown", "quadratic", "markdown",
    ]
    for marker in ("````", "~~~"):
        example = marker + "markdown\n" + fence(first) + marker + "\n"
        assert [b.kind for b in message_blocks(example + fence(second))] == [
            "markdown", "quadratic", "markdown",
        ]
    assert message_blocks(fence(first).removesuffix("```\n"))[0].kind == "markdown"
    assert message_blocks(fence(first).replace("\n", "\r\n"))[0].kind == "slice"
    with pytest.raises(ValueError):
        message_blocks(fence(first) * 2)
    with pytest.raises(ValueError):
        message_blocks(fence({**first, "script": "alert(1)"}))
    with pytest.raises(ValueError):
        message_blocks(fence({"v": 1, "id": "a", "kind": "study", "title": "课程",
                              "goal": "开启课程"}))
    linked = {**second, "link": ["a"], "group": "curves"}
    peer = {**linked, "id": "c", "coefficients": [1, 0, -1]}
    assert message_blocks(fence(linked) + fence(peer))[2].link == ["a"]
    for invalid in ({"link": ["b"]}, {"group": "elsewhere"}, {"coefficients": [2, 0, 0]}):
        with pytest.raises(ValueError):
            message_blocks(fence(linked) + fence({**peer, **invalid}))
    with pytest.raises(ValueError):
        message_blocks(fence(linked) + "另一个问题\n" + fence(peer))


def test_simulation_labels_only_bound_local_outputs():
    wave = {
        "v": 1, "id": "wave", "kind": "simulation", "title": "简谐振动", "axis": "t",
        "parameters": [{"key": "t", "label": "时间 s", "low": 0, "high": 4, "value": 1}],
        "steps": [{"key": "phase", "op": "mul", "args": ["t", 2]},
                  {"key": "y", "op": "sin", "args": ["phase"], "label": "位移 m"}],
    }

    def parse(**changes):
        return message_blocks("```leornian-ui\n" + json.dumps({**wave, **changes}) + "\n```")

    assert parse()[0].steps[-1].args == ["phase"]
    for changes in (
        {"axis": "y"},
        {"parameters": [{**wave["parameters"][0], "value": 5}]},
        {"steps": list(reversed(wave["steps"]))},
        {"steps": [{**wave["steps"][1], "args": ["t", 1]}]},
        {"steps": [{**wave["steps"][1], "op": "run", "args": ["t"]}]},
        {"steps": [{**wave["steps"][1], "key": "t", "args": ["t"]}]},
    ):
        with pytest.raises(ValueError):
            parse(**changes)


def test_transition_preserves_only_confirmed_branch_and_no_learning_credit(
    database, workflow, session, workspace_home, tmp_path,
):
    from deeptutor.services.session import get_session_store

    owner = tmp_path / "owner.json"
    owner.write_text(json.dumps({"actor": str(session.actor.id)}))
    client = TestClient(create_app(Settings(
        database_url=database.url, workspace_home=str(workspace_home),
        workspace_owner_file=str(owner),
    )))
    client.headers["Authorization"] = f"Bearer {session.token}"
    sid = str(uuid4())

    async def seed():
        store = get_session_store()
        await store.create_session(session_id=sid)
        question = await store.add_message(sid, "user", "函数的参数如何变化？")
        await store.add_message(sid, "assistant", "另一分支", parent_message_id=question)
        return await store.add_message(
            sid, "assistant", "继续学二次函数", parent_message_id=question,
        )

    leaf = asyncio.run(seed())
    data = {"session_id": sid, "message_id": leaf, "goal": "系统学习二次函数", "confirmed": True}
    rejected = client.post("/v1/dialogues/learning", json={**data, "confirmed": False})
    assert rejected.status_code == 422
    assert client.post("/v1/dialogues/learning", json={**data, "confirmed": 1}).status_code == 422
    store = get_session_store()
    note = asyncio.run(store.add_message(
        sid, "assistant", "笔记内容", capability="immersive_reading",
    ))
    assert client.post("/v1/dialogues/learning", json={
        **data, "message_id": note,
    }).status_code == 404
    suggestion = asyncio.run(store.add_message(
        sid, "assistant", '```leornian-ui\n{"v":1,"kind":"study","goal":"另一学习目标",'
        '"id":"a","title":"学习"}\n```',
    ))
    assert client.post("/v1/dialogues/learning", json={
        **data, "message_id": suggestion,
    }).status_code == 409
    accepted = client.post("/v1/dialogues/learning", json=data)
    assert accepted.status_code == 200, accepted.text
    workflow.process_goal(event_id(database, accepted.json()["job_id"]))
    receipt = client.post("/v1/dialogues/learning", json=data).json()
    assert client.post("/v1/dialogues/learning", json=data).json() == receipt
    cid = receipt["conversation_id"]
    url = f"/v1/conversations/{cid}/origin"
    assert [item["content"] for item in client.get(url).json()] == [
        "函数的参数如何变化？", "继续学二次函数",
    ]
    snapshot = workflow.snapshot(session.token)
    assert len(snapshot.goals) == 1 and not snapshot.plans
    assert not snapshot.conversations[0].studied_nodes
    assert snapshot.conversations[0].origin.message_id == leaf
    assert snapshot.goals[0].material_scope is None
    assert "另一分支" not in snapshot.goals[0].motivation
    assert asyncio.run(store.soft_delete_session(sid))
    assert client.get(url).status_code == 404
    assert asyncio.run(store.restore_session(sid))
    assert client.get(url).status_code == 200
    asyncio.run(store.update_session_preferences(sid, {"note_document_id": "private"}))
    assert client.get(url).status_code == 404
    asyncio.run(store.update_session_preferences(sid, {"note_document_id": ""}))
    owner.write_text(json.dumps({"actor": str(uuid4())}))
    assert client.get(url).status_code == 404


def test_chat_rechecks_selected_material_and_profile_before_dispatch(
    database, session, saved_provider, material_setup,
):
    from deeptutor.multi_user.models import LOCAL_ADMIN_ID
    from deeptutor.services.session import get_session_store

    client, catalog, settings = saved_provider
    catalog.update(select_course_flash)
    service, goal, data = material_setup
    version = service.import_text(session.token, str(uuid4()), data)
    index = client.post("/v1/rag/index-jobs", json={
        "goal_id": str(goal.id), "document_id": str(version.document_id),
        "document_revision": 1, "expected_revision": 0,
    })
    assert index.status_code == 202, index.text
    MaterialIntakeWorkflow(database, settings).execute(UUID(index.json()["id"]))
    course = TutorWorkflow(database, settings).conversation(session.token, goal.id)
    source = WorkspaceOrigin(session_id=str(uuid4()), message_id=2)
    asyncio.run(get_session_store().create_session(session_id=source.session_id))
    with database.transaction() as conn:
        PgTutorStore(conn).attach_origin(session.actor, course.id, source)
        models = UserModels(conn, settings)
        config = models.resolve_chat(session.actor, models.binding(session.actor, "tutor.v1"))
        TeachingStyle(conn).edit(
            session.actor, "detail", StyleInput(expected_revision=0, choice="逐步展开讲解"),
        )
    channel = dict(model=config.model_name, base_url=config.model_base_url,
                   api_key=config.model_api_key)
    assert DialogueSupport.prepare(database, settings, source.session_id, "你好", **channel) is None
    assert DialogueSupport.prepare(
        database, settings, "other-chat", "查教材 Iteration", **channel,
    ) is None
    support = DialogueSupport.prepare(
        database, settings, source.session_id, "请按我的偏好教我教材中的 Iteration", **channel,
    )
    assert support and support.evidence and "逐步展开讲解" in support.prompt()
    turn = DialogueTurn.start(database, LOCAL_ADMIN_ID, source.session_id, str(uuid4()), "chat")
    call = turn.dispatch("fixture", config.model_name, [], "high", check_context=support.verify)
    turn.complete(call, {"prompt_tokens": 4}, "stop", 0.1)
    turn.finish("succeeded")
    path = f"/v1/dialogues/{source.session_id}/runs/{turn.id}/passages"
    result = client.get(path)
    assert result.status_code == 200, result.text
    assert result.json() == [item.model_dump(mode="json") for item in support.evidence]
    service.revoke(session.token, version.document_id, 1,
                   DocumentPermissionAction(expected_revision=1, action="revoke"))
    assert client.get(path).status_code == 409
    guarded = DialogueTurn.start(database, "local", source.session_id, str(uuid4()), "chat")
    with pytest.raises(BusinessError, match="not allowed"):
        guarded.dispatch("fixture", config.model_name, [], "high", check_context=support.verify)
    guarded.finish("failed")
    with database.transaction(snapshot=True) as conn:
        assert not conn.execute(
            "SELECT id FROM runtime.external_calls WHERE dialogue_id=%s", (guarded.id,),
        ).fetchone()


def test_origin_attachments_are_read_at_source_only_for_the_confirmed_branch(
    database, session, workspace_home, tmp_path, workflow, monkeypatch,
):
    from deeptutor.services import storage
    from deeptutor.services.session import get_session_store

    owner = tmp_path / "identity.json"
    owner.write_text(json.dumps({"actor": str(session.actor.id)}))
    client = TestClient(create_app(Settings(
        database_url=database.url, workspace_home=str(workspace_home),
        workspace_owner_file=str(owner),
    )))
    client.headers["Authorization"] = f"Bearer {session.token}"
    files = storage.LocalDiskAttachmentStore(root=tmp_path / "files")
    monkeypatch.setattr(storage, "get_attachment_store", lambda: files)
    sid = str(uuid4())
    store = get_session_store()

    async def seed():
        await store.create_session(session_id=sid)
        url = await files.put(
            session_id=sid, attachment_id="local-1", filename="讲义.pdf", data=b"original",
        )
        attachments = [{"id": "local-1", "url": url, "extracted_text": "private-text"},
                       {"id": "other", "url": "/files/attachments/elsewhere/other/lesson.pdf"}]
        question = await store.add_message(sid, "user", "学习课本", attachments=attachments)
        leaf = await store.add_message(sid, "assistant", "好", parent_message_id=question)
        sibling = await store.add_message(sid, "user", "另一分支", attachments=attachments)
        return question, leaf, sibling

    question, leaf, sibling = asyncio.run(seed())
    data = {"session_id": sid, "message_id": leaf, "goal": "基础函数学习", "confirmed": True}
    receipt = client.post("/v1/dialogues/learning", json=data).json()
    workflow.process_goal(event_id(database, receipt["job_id"]))
    course = client.post("/v1/dialogues/learning", json=data).json()["conversation_id"]
    path = f"/v1/conversations/{course}/origin"
    origin = client.get(path)
    assert "private-text" not in origin.text and "/files/attachments/" not in origin.text
    attachment, = origin.json()[0]["attachments"]
    assert attachment["filename"] == "讲义.pdf" and attachment["size"] == 8
    params = {"revision": attachment["revision"]}
    read = f"{path}/{question}/attachments/local-1"
    assert client.get(read, params=params).content == b"original"
    assert client.get(f"{path}/{sibling}/attachments/local-1", params=params).status_code == 409
    assert client.get(read, params={"revision": "older"}).status_code == 409
    assert asyncio.run(store.soft_delete_session(sid))
    assert client.get(read, params=params).status_code == 404
