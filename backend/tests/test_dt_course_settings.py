from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from test_generated_lessons import execute
from test_generated_lessons import lesson_setup as lesson_setup

from leornian.agent_runtime.repository import Runs
from leornian.agent_runtime.tools import REGISTRY
from leornian.bootstrap.teaching_context import TeachingContext
from leornian.bootstrap.tutor import TutorWorkflow
from leornian.entrypoints.api import create_app
from leornian.modules.tutor.application import Tutor
from leornian.modules.tutor.contracts import PlanningInput, TurnInput
from leornian.modules.tutor.deliveries import Deliveries
from leornian.modules.tutor.infrastructure import PgTutorStore
from leornian.platform.config import Settings


def test_usage_counts_dispatches_by_owner_local_date_model_and_task(database, workflow, session):
    other = workflow.create_session("Other settings learner")
    at = datetime(2025, 12, 31, 18, tzinfo=UTC)
    with database.transaction() as db:

        def receipt(owner, status, usage, *, model=True, sent=at):
            db.execute(
                "INSERT INTO runtime.external_calls(id,actor_id,operation_ref,step,status,endpoint,"
                "request,policy_snapshot,context_manifest,usage,dispatched_at) "
                "VALUES (%s,%s,%s,1,%s,'test',%s,'{}',%s,%s,%s)",
                (
                    uuid4(),
                    owner,
                    uuid4(),
                    status,
                    Jsonb({"model": "test-model"}),
                    Jsonb(
                        {"model_binding": {}, "operation": "material-ocr.v1"}
                        if model
                        else {"operation": "tavily-search"}
                    ),
                    Jsonb(usage) if usage is not None else None,
                    sent,
                ),
            )

        # The account report must not inherit the conversation view's 100-row limit.
        for _ in range(101):
            receipt(session.actor.id, "result_recorded", {"total_tokens": 2})
        receipt(session.actor.id, "result_recorded", {"total_tokens": 0})
        receipt(session.actor.id, "result_recorded", {"input_tokens": 4, "output_tokens": 2})
        receipt(session.actor.id, "unknown", None)
        receipt(session.actor.id, "dispatching", None)
        receipt(session.actor.id, "not_sent", {"total_tokens": 999}, sent=None)
        receipt(session.actor.id, "result_recorded", {"total_tokens": 999}, model=False)
        receipt(other.actor.id, "result_recorded", {"total_tokens": 888})
    client = TestClient(create_app(Settings(database_url=database.url)))
    url = "/v1/model-usage?year=2026&zone=Asia/Shanghai"
    assert client.get(url).status_code == 401
    client.headers["Authorization"] = "Bearer " + session.token
    report = client.get(url).json()
    assert report["totals"] == {
        "calls": 105,
        "reported_calls": 102,
        "reported_tokens": 202,
        "estimated_calls": 1,
        "estimated_tokens": 6,
        "missing_usage_calls": 2,
        "unknown_result_calls": 1,
        "pending_calls": 1,
        "input_tokens": 4,
        "output_tokens": 2,
    }
    assert report["days"] == [{"day": "2026-01-01", **report["totals"]}]
    assert report["groups"] == [
        {"model": "test-model", "task": "material-ocr.v1", **report["totals"]}
    ]
    assert client.get("/v1/model-usage?year=2026&zone=UTC").json()["totals"]["calls"] == 0
    assert client.get("/v1/model-usage?year=2026&zone=Invalid").status_code in (400, 422)


def test_progress_uses_confirmed_version_and_keeps_other_learners_out(
    database,
    workflow,
    session,
    lesson_setup,
):
    tutor, settings, plan, _, conversation, doc = lesson_setup
    client = TestClient(create_app(settings))
    client.headers["Authorization"] = "Bearer " + session.token
    first = client.get("/v1/course-progress").json()
    assert first == [
        {
            "plan_id": str(plan.id),
            "revision_id": str(plan.latest.id),
            "title": plan.latest.document.title,
            "revision": 1,
            "confirmed": False,
            "nodes": [
                {
                    "key": "paths",
                    "title": "Inspect paths",
                    "concept_passed_at": None,
                    "execution_passed_at": None,
                }
            ],
        }
    ]
    tutor.confirm_plan(session.token, plan.id, 1)
    new = tutor.submit_plan(
        session.token,
        conversation.id,
        str(uuid4()),
        PlanningInput(text="Revise the route", expected_revision=1),
    )
    execute(tutor, settings, new.run_id, {**doc, "title": "New draft"})
    assert workflow.snapshot(session.token).plans[0].latest.revision == 2
    assert client.get("/v1/course-progress").json() == [{**first[0], "confirmed": True}]
    client.headers["Authorization"] = "Bearer " + workflow.create_session("Other route").token
    assert client.get("/v1/course-progress").json() == []


def test_archive_transfer_and_restore_preserve_published_history(
    database,
    workflow,
    session,
    lesson_setup,
):
    _, settings, _, _, conversation, _ = lesson_setup
    ident = str(conversation.id)
    client = TestClient(create_app(settings))
    client.headers["Authorization"] = "Bearer " + session.token
    path, directory = f"/v1/conversations/{ident}/recent-entry", "/v1/course-conversations"
    detail = f"{directory}/{ident}"
    with database.transaction() as db:
        PgTutorStore(db).request_turn(conversation.id, str(uuid4()), "unpublished example")
    assert client.get(detail).json() == client.get(directory).json()[0]
    downloaded = client.get(detail + "/transcript")
    assert (
        downloaded.status_code == 200 and "attachment" in downloaded.headers["content-disposition"]
    )
    doc = downloaded.json()
    assert [t["user_text"] for t in doc["turns"]] == ["Plan a short lesson"]
    notes = client.post("/v1/course-transcripts/import", json=doc).json()
    assert len(notes["note_ids"]) == 1
    assert client.post("/v1/course-transcripts/import", json=doc).json() == notes
    assert "Plan a short lesson" in client.get("/v1/study-notes").json()[0]["body"]
    assert client.delete(path).json()["hidden_from_recents"]
    assert client.get(detail).json()["archived"]
    assert not client.put(path).json()["hidden_from_recents"]
    cursor = workflow.snapshot(session.token).cursor
    assert not client.put(path).json()["hidden_from_recents"]
    assert workflow.snapshot(session.token).cursor == cursor
    assert client.get(detail + "/transcript").json() == doc
    other = {"Authorization": "Bearer " + workflow.create_session("Other").token}
    assert client.get(directory, headers=other).json() == []
    assert client.get(detail + "/transcript", headers=other).status_code == 404
    assert client.put(path, headers=other).status_code == 404
    assert client.get("/v1/study-notes", headers=other).json() == []
    assert client.delete(f"/v1/goals/{conversation.goal_id}").status_code == 200
    assert client.get(directory).json() == []
    assert client.get(detail).status_code == client.put(path).status_code == 404


def test_configured_language_reaches_the_author_without_becoming_learner_text(
    database, session, lesson_setup
):
    _, settings, _, _, conversation, _ = lesson_setup
    tutor = TutorWorkflow(database, replace(settings, delivery_enabled=True))
    data = TurnInput(text="What does a loop do?", response_language="ja")
    accepted = tutor.submit(session.token, conversation.id, str(uuid4()), data)
    with database.transaction() as db:
        store = PgTutorStore(db)
        turn = store.get_turn(conversation.id, accepted.turn_id)
        role = TeachingContext.role(
            db,
            Runs(db).lock(accepted.run_id),
            Tutor(store),
            turn,
            Deliveries(db).for_run(accepted.run_id),
        )
        assert role.context_manifest["response_language"] == "ja"
        assert "selected reply language is ja" in role.messages[0]["content"]
        assert turn.user_text == data.text


def test_disabled_capability_filters_the_real_run_and_replay_keeps_original_contract(
    database,
    workflow,
    session,
    lesson_setup,
):
    _, settings, _, _, conversation, _ = lesson_setup
    settings = replace(settings, delivery_enabled=True)
    tutor = TutorWorkflow(database, settings)
    client = TestClient(create_app(settings))
    client.headers["Authorization"] = "Bearer " + session.token
    path = "/v1/course-capabilities/hints"
    assert client.put(path, json={"enabled": False}).json()["hints"] is False
    directory = client.get("/v1/course-tools").json()
    internal = {"read_course_context", "context_compact"}
    public_names = [name for name in REGISTRY if name not in internal]
    assert [tool["name"] for tool in directory] == public_names
    assert all(set(tool) == {"name", "description", "effect"} for tool in directory)
    assert TestClient(create_app(settings)).get("/v1/course-tools").status_code == 401
    assert client.put("/v1/course-tools", json={"enabled": True}).status_code == 405
    other = {"Authorization": "Bearer " + workflow.create_session("Other settings").token}
    assert client.get("/v1/course-capabilities", headers=other).json()["hints"] is True
    data = TurnInput.model_validate(
        {
            "text": "Explain a loop",
            "presentation_capabilities": {
                "versions": ["learning_composition.v2"],
                "actions": ["learning_hints.v1", "learning_demo_events.v1"],
            },
        }
    )
    key = str(uuid4())
    accepted = tutor.submit(session.token, conversation.id, key, data)
    with database.transaction() as db:
        tools = Runs(db).lock(accepted.run_id)["tool_contracts"]
        assert "prepare_learning_hint_composition" not in tools
        assert "prepare_learning_demo_composition" in tools
    assert client.put(path, json={"enabled": True}).json()["hints"] is True
    assert tutor.submit(session.token, conversation.id, key, data) == accepted
