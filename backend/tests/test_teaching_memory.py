import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb
from test_concept_gates import gate_setup as gate_setup
from test_dynamic_plans import document, run
from test_dynamic_plans import setup_planner as setup_planner
from test_generated_lessons import execute, lesson_document
from test_item_supply import supply_setup as supply_setup
from test_python_execution import program
from test_python_execution import python_setup as python_setup
from test_python_practice import complete
from test_python_practice import practice_setup as practice_setup

from leornian.agent_runtime.course_prompt import APPEND_ONLY_HISTORY_LAYOUT
from leornian.agent_runtime.tools import CourseContextRead
from leornian.bootstrap.teaching_context import TeachingContext
from leornian.bootstrap.teaching_memory import TeachingMemory, encoded_size
from leornian.modules.assessment.python_contracts import PythonPracticeSubmission
from leornian.modules.identity.application import Identity
from leornian.modules.identity.infrastructure import PgIdentityStore
from leornian.modules.item_bank.supply import Packs
from leornian.modules.knowledge.application import Knowledge
from leornian.modules.knowledge.contracts import SourceInput
from leornian.modules.learning.contracts import LessonRequestInput
from leornian.modules.learning.planning import Plans
from leornian.modules.tutor.application import Tutor
from leornian.modules.tutor.contracts import PlanningInput, TeachingFocus
from leornian.modules.tutor.infrastructure import PgTutorStore
from leornian.modules.tutor.learning_memory import LearningMemory
from leornian.modules.tutor.route_requirements import RouteRequirementChange, RouteRequirements
from leornian.shared_kernel.errors import BusinessError


@pytest.fixture
def memory_setup(database, session, setup_planner):
    tutor, settings, conversation = setup_planner
    with database.transaction() as connection:
        actor = Identity(PgIdentityStore(connection)).authenticate(session.token)
        knowledge = Knowledge(connection)
        sources = []
        for name in ("earlier", "current"):
            source, _ = knowledge.create(
                actor, conversation.goal_id, str(uuid4()),
                SourceInput(
                    title=name, source_url=f"https://owned.invalid/{name}",
                    excerpt="Use pathlib.Path.iterdir for read-only path iteration.",
                ),
            )
            knowledge.admit(actor, source.id, 1, datetime.now(UTC) + timedelta(days=1))
            sources.append(source)
    route = document(sources=[{"source_id": str(sources[0].id), "revision": 1}])
    route["nodes"][1]["source_refs"] = [{"source_id": str(sources[1].id), "revision": 1}]
    accepted = tutor.submit_plan(
        session.token, conversation.id, str(uuid4()),
        PlanningInput(text="Teach a two-node project.", expected_revision=0),
    )
    run(setup_planner, accepted.run_id, route)
    with database.transaction() as connection:
        plan = Plans(connection).for_goal(actor, conversation.goal_id)
    tutor.confirm_plan(session.token, plan.id, 1)
    focus = TeachingFocus(
        kind="node", plan_id=plan.id, expected_plan_revision=1, node_key="organizer",
    )
    return SimpleNamespace(
        database=database, tutor=tutor, settings=settings, conversation=conversation,
        actor=actor, plan=plan, sources=sources, focus=focus,
    )


def save_turn(state, *, node="paths", text="I can list files.", reply="Use Path.iterdir.",
              complete=True, revision=1, at=None):
    with state.database.transaction() as connection:
        store = PgTutorStore(connection)
        turn, _ = store.request_turn(state.conversation.id, str(uuid4()), text)
        store.bind_focus(turn.id, TeachingFocus(
            kind="node", plan_id=state.plan.id, expected_plan_revision=revision, node_key=node,
        ))
        if complete:
            store.complete(turn.id, reply)
        if at is not None:
            connection.execute(
                "UPDATE tutor.turns SET created_at=%s,completed_at=%s WHERE id=%s",
                (at, at if complete else None, turn.id),
            )
        return turn.id


def build(state, **kwargs):
    with state.database.transaction() as connection:
        return TeachingMemory.build_in(
            connection, state.actor, state.conversation, state.focus, **kwargs,
        )


def test_old_cross_node_deliveries_and_quoted_self_report_rebuild_without_mastery(memory_setup):
    state = memory_setup
    old = save_turn(state, text="Use snake_case names.", reply="Iterate with Path.iterdir().")
    save_turn(state, reply="UNDELIVERED CANDIDATE", complete=False)
    save_turn(state, reply="DIFFERENT REVISION", revision=2)
    with state.database.transaction() as connection:
        requirements = RouteRequirements(connection)
        snapshot = {"revision": 0, "learner_messages": [
            {"turn_id": str(old), "text": "Use snake_case names."},
        ]}
        requirements.accept(state.conversation.id, old, snapshot, [
            RouteRequirementChange(
                key="preferences", value="snake_case names", source_turn_id=old,
                source_quote="Use snake_case names.",
            ),
        ])
        context, manifest = TeachingContext.build(
            connection, state.actor, state.conversation, state.focus,
        )
    memory = context["learning_memory"]
    assert memory["delivered_teaching"][0]["node_key"] == "paths"
    assert memory["delivered_teaching"][0]["extracts"][0]["turn_id"] == str(old)
    assert memory["learner_stated"]["facts"]["preferences"]["source_quote"]["text"] == (
        "Use snake_case names."
    )
    assert memory["learner_messages"][0]["kind"] == "learner_self_report"
    assert all(
        dimension["status"] == "unobserved" for dimension in memory["assessment"]["dimensions"]
    )
    assert memory["project_state"]["submissions"] == []
    assert "UNDELIVERED" not in json.dumps(memory)
    assert "DIFFERENT REVISION" not in json.dumps(memory)
    assert manifest["learning_memory"]["turn_ids"] == [str(old)]


def test_delivered_lesson_uses_actual_document_instead_of_saved_notice(memory_setup, session):
    state = memory_setup
    accepted = state.tutor.submit_lesson(
        session.token, state.plan.id, str(uuid4()),
        LessonRequestInput(
            expected_plan_revision=1, node_key="paths", instruction="Show an actual path example.",
        ),
    )
    execute(state.tutor, state.settings, accepted.run_id, lesson_document(state.sources[0]))
    memory, manifest = build(state)
    extracts = memory["delivered_teaching"][0]["extracts"]
    lesson = next(item for item in extracts if item["kind"] == "lesson")
    assert lesson["lesson_id"] in manifest["lesson_ids"]
    assert lesson["sections"][0]["heading"] == "Iterate over directory children"
    assert 'Path(".").iterdir()' in lesson["sections"][0]["code_example"]["text"]
    assert "First inspect entries" in lesson["excerpt"]["text"]
    assert memory["assessment"]["total_receipts"] == 0
    next_lesson = state.tutor.submit_lesson(
        session.token, state.plan.id, str(uuid4()),
        LessonRequestInput(
            expected_plan_revision=1, node_key="organizer", instruction="Continue the project.",
        ),
    )
    sent = execute(
        state.tutor, state.settings, next_lesson.run_id, lesson_document(state.sources[1]),
    )
    next_context = json.loads(sent[0]["messages"][1]["content"])
    assert next_context["learning_memory"]["delivered_teaching"][0]["extracts"][0]["lesson_id"] == (
        lesson["lesson_id"]
    )


def test_branch_and_request_boundary_do_not_pull_mainline_or_later_delivery(memory_setup):
    state = memory_setup
    at = datetime.now(UTC) - timedelta(minutes=3)
    old = save_turn(state, reply="BEFORE REQUEST", at=at)
    current = save_turn(state, node="organizer", complete=False, at=at + timedelta(minutes=1))
    save_turn(state, reply="AFTER REQUEST", at=at + timedelta(minutes=2))
    memory, manifest = build(state, before_turn_id=current)
    assert manifest["turn_ids"] == [str(old)]
    assert "AFTER REQUEST" not in json.dumps(memory)
    branch, _ = build(state, branch_id=uuid4(), before_turn_id=current)
    assert branch["delivered_teaching"] == [] and branch["learner_messages"] == []
    with state.database.transaction() as connection:
        with pytest.raises(BusinessError, match="conversation not found"):
            TeachingMemory.build_in(
                connection, state.actor,
                state.conversation.model_copy(update={"id": uuid4()}), state.focus,
            )


def test_revoked_old_source_is_removed_and_frozen_origin_cannot_publish(memory_setup):
    state = memory_setup
    save_turn(state, reply="PROTECTED EARLIER TEXT")
    _, frozen = build(state)
    with state.database.transaction() as connection:
        Knowledge(connection).revoke(state.actor, state.sources[0].id, 1)
    memory, manifest = build(state)
    assert memory["delivered_teaching"] == []
    assert memory["omissions"]["unavailable_nodes"] == 1
    assert "PROTECTED EARLIER TEXT" not in json.dumps(memory)
    assert manifest["turn_ids"] == []
    with state.database.transaction() as connection:
        with pytest.raises(BusinessError) as error:
            TeachingMemory.require_current_in(
                connection, state.actor, state.conversation.goal_id, frozen,
            )
        assert error.value.code == "source_not_current"


def test_large_history_fits_budget_and_retains_exact_references(memory_setup):
    state = memory_setup
    for index in range(12):
        save_turn(state, text=f"Question {index}: " + "query " * 300,
                  reply=f"Delivered {index}: " + "pathlib " * 700)
    memory, manifest = build(state, max_chars=6000)
    assert encoded_size(memory) <= 6000
    assert memory["delivered_teaching"][0]["delivered_count"] == 12
    assert len(manifest["turn_ids"]) == 2
    assert all(
        item["excerpt"]["truncated"] and item["excerpt"]["start"] == 0
        for item in memory["delivered_teaching"][0]["extracts"]
    )


def test_continuous_history_appends_full_public_dialogue_across_node_revisits(memory_setup):
    state = memory_setup
    state.focus = state.focus.model_copy(update={"node_key": "paths"})
    question = "Exact learner input " * 80
    reply = "Exact published teaching " * 160
    first = [save_turn(state, text=f"{index} {question}", reply=f"{index} {reply}")
             for index in range(3)]
    before = save_turn(state, node="paths", complete=False)
    initial, initial_manifest = build(
        state, node_dialogue=True, continuous_history=True, before_turn_id=before, max_chars=4500,
    )
    assert [item["turn_id"] for item in initial["conversation_history"]] == [
        str(turn_id) for turn_id in first
    ]
    assert initial["conversation_history"][0]["learner_text"] == f"0 {question}"
    assert initial["conversation_history"][0]["tutor_text"] == f"0 {reply}"
    assert len(initial_manifest["turn_ids"]) == 2
    assert initial_manifest["conversation_history_version"] == 1
    assert list(initial["teaching_events"]) == [str(first[0])]
    later = [
        save_turn(state, text="Another exact request.", reply="Another published reply."),
        save_turn(state, node="organizer", text="Later node request.", reply="Later node reply."),
    ]
    current = save_turn(state, node="paths", complete=False)
    following, manifest = build(
        state, node_dialogue=True, continuous_history=True, before_turn_id=current, max_chars=4500,
    )
    history = following["conversation_history"]
    assert history[:len(first)] == initial["conversation_history"]
    assert [item["turn_id"] for item in history] == [str(turn_id) for turn_id in [*first, *later]]
    assert history[-1]["focus"]["node_key"] == "organizer"
    assert {str(turn_id) for turn_id in [*first, *later]} <= set(manifest["prior_turn_ids"])


def test_continuous_history_obeys_publication_passage_revision_and_branch_boundaries(memory_setup):
    state = memory_setup
    at = datetime.now(UTC) - timedelta(minutes=5)
    old = save_turn(state, reply="VISIBLE EARLIER REPLY", at=at)
    selected = save_turn(state, reply="PASSAGE-BOUND REPLY", at=at + timedelta(seconds=10))
    late = save_turn(state, reply="PUBLISHED AFTER REQUEST", at=at + timedelta(seconds=20))
    save_turn(state, reply="UNPUBLISHED REPLY", complete=False, at=at + timedelta(seconds=30))
    save_turn(state, reply="OTHER PLAN REVISION", revision=2, at=at + timedelta(seconds=40))
    current = save_turn(state, node="organizer", complete=False, at=at + timedelta(minutes=1))
    save_turn(state, reply="LATER REQUEST", at=at + timedelta(minutes=2))
    passage = {
        "document_id": str(uuid4()), "document_revision": 1, "block_id": str(uuid4()),
        "span": {"start": 0, "end": 10}, "content_digest": "0" * 64,
    }
    with state.database.transaction() as connection:
        connection.execute("UPDATE tutor.turns SET selected_passage=%s WHERE id=%s",
                           (Jsonb(passage), selected))
        connection.execute("UPDATE tutor.turns SET completed_at=%s WHERE id=%s",
                           (at + timedelta(minutes=2), late))
    memory, manifest = build(
        state, node_dialogue=True, continuous_history=True, before_turn_id=current,
    )
    assert [item["turn_id"] for item in memory["conversation_history"]] == [str(old)]
    assert memory["conversation_history"][0]["tutor_text"] == "VISIBLE EARLIER REPLY"
    assert manifest["prior_turn_ids"] == [str(old)]
    with state.database.transaction() as connection:
        assert LearningMemory(connection).delivered(
            state.actor, state.conversation.id, state.focus, branch_id=uuid4(),
            before_turn_id=current, node_dialogue=True, all_history=True,
        ) == []


def test_continuous_history_rechecks_revoked_sources_after_recent_window_moves(memory_setup):
    state = memory_setup
    ids = [save_turn(state, reply=f"EARLIER AUTHORIZED REPLY {index}") for index in range(4)]
    current = save_turn(state, node="organizer", complete=False)
    memory, frozen = build(
        state, node_dialogue=True, continuous_history=True, before_turn_id=current,
    )
    assert [item["turn_id"] for item in memory["conversation_history"]] == [
        str(turn_id) for turn_id in ids
    ]
    with state.database.transaction() as connection:
        Knowledge(connection).revoke(state.actor, state.sources[0].id, 1)
    fresh, manifest = build(
        state, node_dialogue=True, continuous_history=True, before_turn_id=current,
    )
    assert fresh["conversation_history"] == []
    assert fresh["teaching_events"] == {}
    assert manifest["conversation_history_version"] == 1
    assert manifest["prior_turn_ids"] == []
    with state.database.transaction() as connection:
        with pytest.raises(BusinessError, match=".+"):
            TeachingMemory.require_current_in(
                connection, state.actor, state.conversation.goal_id, frozen,
            )


def test_continuous_history_binds_node_sources_beyond_the_current_route_node(
    memory_setup, monkeypatch,
):
    state = memory_setup
    state.focus = state.focus.model_copy(update={"node_key": "paths"})
    old = save_turn(state, node="organizer", reply="PUBLISHED LATER-NODE REPLY")
    current = save_turn(state, node="paths", complete=False)

    def public_turn(connection, actor, goal_id, row, delivery, node, run_id):
        return {
            "turn_id": str(row["id"]), "completed_at": row["completed_at"].isoformat(),
            "focus": row["context_focus"], "sources": [], "material_citations": [],
        }

    monkeypatch.setattr(TeachingMemory, "_turn", staticmethod(public_turn))
    memory, frozen = build(
        state, node_dialogue=True, continuous_history=True, before_turn_id=current,
    )
    assert memory["conversation_history"][0]["turn_id"] == str(old)
    assert {"source_id": str(state.sources[1].id), "revision": 1} in frozen["sources"]
    with state.database.transaction() as connection:
        Knowledge(connection).revoke(state.actor, state.sources[1].id, 1)
    fresh, _ = build(
        state, node_dialogue=True, continuous_history=True, before_turn_id=current,
    )
    assert fresh["conversation_history"] == []
    with state.database.transaction() as connection:
        with pytest.raises(BusinessError, match=".+"):
            TeachingMemory.require_current_in(
                connection, state.actor, state.conversation.goal_id, frozen,
            )


@pytest.mark.parametrize("revoked_source", [0, 1])
@pytest.mark.parametrize(
    "layout", ["append-only-history.v9", "append-only-history.v10", "append-only-history.v11",
               "append-only-history.v12", "append-only-history.v13", "append-only-history.v14",
               "append-only-history.v15", "append-only-history.v16", APPEND_ONLY_HISTORY_LAYOUT],
)
def test_published_recall_reads_only_frozen_cross_node_origins_with_current_permission(
    memory_setup, monkeypatch, revoked_source, layout,
):
    from leornian.bootstrap import course_context_recall

    state = memory_setup
    old = save_turn(state, reply="EXACT CROSS-NODE ORIGINAL")
    current = save_turn(state, node="organizer", complete=False)
    _, memory = build(
        state, node_dialogue=True, continuous_history=True, before_turn_id=current,
    )
    task = {
        "id": uuid4(), "author_messages": [],
        "context_manifest": {"node_turn_contract": 1, "learning_memory": memory},
    }
    frozen = SimpleNamespace(context_manifest={
        **task["context_manifest"], "course_prompt_layout": layout,
    })
    monkeypatch.setattr(course_context_recall.Runs, "latest", lambda *_: frozen)
    monkeypatch.setattr(course_context_recall.Runs, "turn_run_ids", lambda *_: {})
    monkeypatch.setattr(course_context_recall.Deliveries, "for_run", lambda *_: task)
    rebound = []
    monkeypatch.setattr(
        course_context_recall.Deliveries, "context",
        lambda self, task_id, messages, manifest: rebound.append(manifest),
    )
    row = {"id": uuid4(), "input_ref": current}
    args = CourseContextRead(turn_id=old)
    with state.database.transaction() as connection:
        result = course_context_recall.recall(
            connection, state.actor, state.conversation, row, state.focus, args,
        )
        assert result["text"] == "EXACT CROSS-NODE ORIGINAL"
        assert rebound[-1]["course_recall"]["turn_ids"] == [str(old)]
        listing = course_context_recall.recall(
            connection, state.actor, state.conversation, row, state.focus,
            CourseContextRead(query="CROSS-NODE"),
        )
        assert listing["items"] == []
        frozen.context_manifest["course_prompt_layout"] = "stable-history.v8"
        with pytest.raises(BusinessError, match="No permitted original"):
            course_context_recall.recall(
                connection, state.actor, state.conversation, row, state.focus, args,
            )
        frozen.context_manifest["course_prompt_layout"] = layout
        Knowledge(connection).revoke(state.actor, state.sources[revoked_source].id, 1)
        with pytest.raises(BusinessError, match=".+"):
            course_context_recall.recall(
                connection, state.actor, state.conversation, row, state.focus, args,
            )


def test_actual_submitted_code_and_failed_result_obey_the_request_boundary(
    database, session, practice_setup,
):
    python, pack, _, real = practice_setup
    with database.transaction() as connection:
        actor = Identity(PgIdentityStore(connection)).authenticate(session.token)
        owned = Packs(connection).row(actor, pack.pack_id)
        plan = Plans(connection).get(actor, owned["plan_id"])
        conversation = Tutor(PgTutorStore(connection)).conversation(actor, plan.goal_id)
    focus = TeachingFocus(
        kind="node", plan_id=plan.id, expected_plan_revision=1, node_key=owned["node_key"],
    )
    state = SimpleNamespace(
        database=database, actor=actor, conversation=conversation, focus=focus, plan=plan,
    )
    before = save_turn(
        state, node=focus.node_key, text="Continue after my submitted code.", complete=False,
    )
    first = python.submit_practice(
        session.token, pack.pack_id, str(uuid4()),
        PythonPracticeSubmission(slot="practice_1", code="print(0)"),
    )
    complete(database, session, first, real, wrong=True)
    memory, manifest = build(state)
    assert memory["project_state"]["submissions"][0]["answer"]["code"]["text"] == "print(0)"
    assert memory["project_state"]["submissions"][0]["source_receipt"] == str(first.id)
    assert memory["unresolved"][0]["outcome"] == "not_passed"
    assert str(first.id) in manifest["receipt_ids"]
    assert "test_cases" not in json.dumps(memory)
    assert "assessment_1" not in json.dumps(memory)
    frozen, frozen_manifest = build(state, before_turn_id=before)
    assert frozen["assessment"]["total_receipts"] == 0
    assert frozen["project_state"]["submissions"] == []
    assert frozen_manifest["receipt_ids"] == [] and frozen_manifest["submission_ids"] == []
    corrected = python.submit_practice(
        session.token, pack.pack_id, str(uuid4()),
        PythonPracticeSubmission(
            slot="practice_1", code=program("practice_1"), previous_attempt_id=first.id,
        ),
    )
    complete(database, session, corrected, real)
    updated, _ = build(state)
    assert updated["project_state"]["submissions"][0]["source_receipt"] == str(corrected.id)
    assert updated["project_state"]["submissions"][0]["answer"]["code"]["text"] == (
        program("practice_1")
    )
    assert updated["assessment"]["total_receipts"] == 2
    assert not any(issue["source_receipt"] == str(first.id) for issue in updated["unresolved"])
