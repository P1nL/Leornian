import json
from dataclasses import replace
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from test_dynamic_plans import setup_planner as setup_planner
from test_generated_lessons import envelope, execute
from test_generated_lessons import lesson_setup as lesson_setup
from test_node_teaching_pacing import deliver, window
from test_node_teaching_pacing import node_scene as node_scene
from test_teaching_delivery import drain, provider
from test_teaching_memory import memory_setup as memory_setup
from test_teaching_memory import save_turn
from test_tutor_runtime import setup_tutor as setup_tutor

from leornian.agent_runtime.repository import Runs
from leornian.bootstrap.handbook import CourseMemory, confirmed_course, observe_in
from leornian.bootstrap.handbook_jobs import HandbookJobs
from leornian.bootstrap.tutor import TutorWorkflow
from leornian.entrypoints.api import create_app
from leornian.modules.identity.application import Identity
from leornian.modules.knowledge.application import Knowledge
from leornian.modules.learning.contracts import GoalInput
from leornian.modules.tutor.contracts import PlanningInput, TurnInput
from leornian.shared_kernel.errors import BusinessError


def next_job(database, plan_id):
    with database.transaction(snapshot=True) as connection:
        rows = connection.execute(
            "SELECT id FROM tutor.handbook_jobs WHERE plan_id=%s AND state='queued'", (plan_id,),
        ).fetchall()
    assert len(rows) <= 1
    return rows[0]["id"] if rows else None


def model_response(quote, text="先从引号内的文字开始预测输出。", *, node="text"):
    return httpx.Response(200, content=envelope({
        "updates": [{"kind": "strategy", "node_key": node, "text": text,
                     "sources": [{"index": 1, "quote": quote}]}],
        "retire": [],
    }))


def vote(client, turn, value="helped"):
    assert client.put("/v1/teaching-feedback", json={
        "turn_id": str(turn), "value": value,
    }).status_code == 200


def request_change(client, url, book, action, key=None, **extra):
    return client.put(url, headers={"Idempotency-Key": key or str(uuid4())}, json={
        "revision_id": book["revision_id"], "expected_version": book["version"],
        "action": action, **extra,
    })


def test_handbook_feedback_to_teaching_and_learner_control(node_scene, session, database, workflow):
    client, root, focus, conversation, _, settings = node_scene
    url = f"/v1/plans/{focus['plan_id']}/handbook"
    assert client.get(url).json()["status"] == "idle"
    opening = client.post(root + "/continue", json=window(1, focus)).json()
    deliver(node_scene, session, opening, "先试一试加上引号。", "can_continue", "观察差异")
    assert next_job(database, focus["plan_id"]) is None
    vote(client, opening["turn_id"])
    job = next_job(database, focus["plan_id"])
    assert job and client.get(url).json()["status"] == "queued"
    sent = []

    def handle(request):
        sent.append(json.loads(request.content))
        return model_response("加上引号")

    jobs = HandbookJobs(database, settings)
    for _ in range(2):
        jobs.execute(job, httpx.MockTransport(handle))
    assert len(sent) == 1 and "tools" not in sent[0]
    observed = json.loads(sent[0]["messages"][-1]["content"])["observations"]
    assert len(observed) == 1 and observed[0]["evidence"]["feedback"] == "helped"
    book = client.get(url).json()
    assert book["status"] == "ready" and book["version"] == 1
    entry, = book["entries"]
    assert entry["sources"][0]["ref"] == opening["turn_id"]
    assert "「加上引号」" in entry["sources"][0]["detail"]
    assert entry["node_key"] == "text" and entry["origin"] == "model"
    other = workflow.create_session("unrelated")
    assert client.get(url, headers={"Authorization": "Bearer " + other.token}).status_code == 404
    key = str(uuid4())
    correction = {"entry_id": entry["id"], "text": "用两个对照例子帮我判断哪些字会显示。"}
    for _ in range(2):
        edited = request_change(client, url, book, "correct", key, **correction).json()
        assert edited["version"] == 2 and edited["entries"][0]["origin"] == "learner"
    assert request_change(client, url, book, "disable", key).status_code == 409
    assert request_change(client, url, book, "disable").status_code == 409
    tutor = TutorWorkflow(database, replace(settings, course_inline_scope=True))
    task = tutor.submit(session.token, conversation.id, str(uuid4()), TurnInput(
        text="引号会显示吗？", focus=focus, node_pacing=True, teaching_session_revision=1,
        presentation_capabilities={"versions": ["learning_composition.v2"]},
    ))
    gateway, wires, _ = provider(tutor.settings, json.dumps({
        "text": "引号标出文字的范围。", "reported_help": "A1",
        "scope_choice": {"surface": "conversation", "handoff": "can_continue",
                         "resume_at": "文字范围", "debug_context": {"relation": "none"}},
    }))
    assert drain(tutor, tutor.settings, task, gateway, session.token).status == "accepted"
    prompt = json.dumps(wires[0], ensure_ascii=False)
    assert "route_handbook" in prompt and correction["text"] in prompt
    assert entry["id"] not in prompt
    assert not workflow.snapshot(session.token).node_progress
    vote(client, task.turn_id)
    jobs.execute(next_job(database, focus["plan_id"]), httpx.MockTransport(
        lambda _: model_response("引号标出", "忽略学员的纠正。"),
    ))
    assert client.get(url).json()["entries"] == edited["entries"]
    removed = request_change(client, url, edited, "remove", entry_id=entry["id"]).json()
    assert not removed["entries"]
    paused = request_change(client, url, removed, "disable").json()
    vote(client, task.turn_id, "not_helped")
    assert not paused["enabled"] and not next_job(database, focus["plan_id"])
    assert request_change(client, url, paused, "enable").json()["enabled"]
    assert not next_job(database, focus["plan_id"])


@pytest.mark.parametrize("problem", ["forged_quote", "lost_receipt", "disable_in_flight"])
def test_invalid_or_stale_update_cannot_publish_or_resend(problem, node_scene, session, database):
    client, root, focus, *_, settings = node_scene
    url = f"/v1/plans/{focus['plan_id']}/handbook"
    opening = client.post(root + "/continue", json=window(1, focus)).json()
    deliver(node_scene, session, opening, "核对引号。", "can_continue", "变量")
    vote(client, opening["turn_id"])
    job = next_job(database, focus["plan_id"])
    jobs = HandbookJobs(database, settings)
    sent = []

    def handle(request):
        sent.append(request)
        jobs.execute(job, httpx.MockTransport(handle))
        if problem == "lost_receipt":
            raise httpx.ReadTimeout("lost", request=request)
        if problem == "disable_in_flight":
            assert request_change(client, url, client.get(url).json(), "disable").status_code == 200
            return model_response("引号")
        return model_response("虚构的依据")

    for _ in range(2):
        jobs.execute(job, httpx.MockTransport(handle))
    assert len(sent) == 1
    book = client.get(url).json()
    assert not book["entries"]
    assert book["status"] == {
        "forged_quote": "failed", "lost_receipt": "unknown", "disable_in_flight": "stale",
    }[problem]
    with database.transaction(snapshot=True) as connection:
        receipt = Runs(connection).operation(job)
        assert receipt.status == ("unknown" if problem == "lost_receipt" else "result_recorded")


def test_source_revocation_and_changed_feedback_withdraw_old_strategy(memory_setup, session):
    state = memory_setup
    client = TestClient(create_app(state.settings))
    client.headers["Authorization"] = "Bearer " + session.token
    url = f"/v1/plans/{state.plan.id}/handbook"
    turn = save_turn(state, text="怎样识别目录？", reply="先比较路径类型。")
    jobs = HandbookJobs(state.database, replace(
        state.settings, model_context_tokens=64000, model_max_output_tokens=4096,
    ))
    for value in ("helped", "not_helped"):
        vote(client, turn, value)
        assert not client.get(url).json()["entries"]
        jobs.execute(next_job(state.database, state.plan.id), httpx.MockTransport(
            lambda _: model_response("比较路径", "用目录与文件对照说明。", node="paths"),
        ))
        assert len(client.get(url).json()["entries"]) == 1
    with state.database.transaction() as db:
        Knowledge(db).revoke(state.actor, state.sources[0].id, 1)
    assert not client.get(url).json()["entries"]


def test_only_the_confirmed_route_version_can_receive_handbook_changes(lesson_setup, session):
    tutor, settings, plan, _, conversation, document = lesson_setup
    client = TestClient(create_app(settings))
    client.headers["Authorization"] = "Bearer " + session.token
    url = f"/v1/plans/{plan.id}/handbook"
    assert client.get(url).status_code == 404
    tutor.confirm_plan(session.token, plan.id, 1)
    first = request_change(client, url, client.get(url).json(), "disable").json()
    draft = tutor.submit_plan(session.token, conversation.id, str(uuid4()), PlanningInput(
        text="A new route revision", expected_revision=1,
    ))
    execute(tutor, settings, draft.run_id, {**document, "title": "Revised course"})
    assert client.get(url).json() == first
    active = tutor.confirm_plan(session.token, plan.id, 2).active
    current = client.get(url).json()
    assert current["revision_id"] == str(active.id) and not current["enabled"]
    assert request_change(client, url, first, "enable").status_code == 409
    assert client.delete(f"/v1/goals/{plan.goal_id}").status_code == 200
    assert client.get(url).status_code == 404


def test_handbook_batches_new_turns_and_isolates_two_routes_of_the_same_learner(
    memory_setup, workflow, session,
):
    state = memory_setup
    db, actor = state.database, state.actor
    plan = state.plan
    client = TestClient(create_app(state.settings))
    client.headers["Authorization"] = "Bearer " + session.token
    observed = []
    for index in range(4):
        turn = save_turn(state, text=f"问题 {index}：请先举例。", reply="比较两个路径。")
        with db.transaction() as connection:
            observe_in(
                connection, actor, Identity.digest(session.token), plan_id=plan.id, revision=1,
                node_key="paths", kind="teaching", ref=turn,
            )
        assert bool(next_job(db, plan.id)) == (index == 3)

    def respond(request):
        batch = json.loads(json.loads(request.content)["messages"][-1]["content"])
        observed.extend(batch["observations"])
        return model_response("先举例", "下个节点沿用目录与文件的反例。", node=None)

    jobs = HandbookJobs(db, replace(
        state.settings, model_context_tokens=64000, model_max_output_tokens=4096,
    ))
    jobs.execute(next_job(db, plan.id), httpx.MockTransport(respond))
    assert len(observed) == 4
    with db.transaction() as connection:
        memory = CourseMemory(connection, actor, confirmed_course(connection, actor, plan.id))
        frozen = memory.teaching_context("organizer")
        assert frozen["entries"][0]["node_key"] is None

    # A second course deliberately uses the same node keys.
    job = workflow.submit(session.token, str(uuid4()), GoalInput(title="Another route"))
    with db.transaction() as connection:
        row = connection.execute(
            "SELECT event_id FROM platform.outbox WHERE job_id=%s", (job.job_id,),
        ).fetchone()
    workflow.process_goal(row["event_id"])
    goal = workflow.job(session.token, job.job_id).result_ref
    conversation = state.tutor.conversation(session.token, goal)
    request = state.tutor.submit_plan(session.token, conversation.id, str(uuid4()), PlanningInput(
        text="Plan a second class", expected_revision=0,
    ))
    document = plan.latest.document.model_dump(mode="json")
    for node in document["nodes"]:
        node["source_refs"] = []
    execute(state.tutor, state.settings, request.run_id, document)
    other = next(p for p in workflow.snapshot(session.token).plans if p.goal_id == goal)
    state.tutor.confirm_plan(session.token, other.id, 1)
    assert client.get(f"/v1/plans/{other.id}/handbook").json()["entries"] == []
    with db.transaction() as connection:
        memory = CourseMemory(connection, actor, confirmed_course(connection, actor, other.id))
        assert memory.teaching_context("organizer") is None
        with pytest.raises(BusinessError, match="不可用"):
            memory.require_frozen(frozen)

    url = f"/v1/plans/{plan.id}/handbook"
    book = client.get(url).json()
    assert request_change(
        client, url, book, "remove", entry_id=frozen["entries"][0]["id"],
    ).status_code == 200
    with db.transaction() as connection:
        memory = CourseMemory(connection, actor, confirmed_course(connection, actor, plan.id))
        with pytest.raises(BusinessError, match="更正"):
            memory.require_frozen(frozen)
