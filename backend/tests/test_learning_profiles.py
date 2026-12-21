from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from test_concept_gates import gate_setup as gate_setup
from test_concept_gates import practice, prepare, submit_data
from test_generated_lessons import execute
from test_generated_lessons import lesson_setup as lesson_setup
from test_item_supply import supply_setup as supply_setup

from leornian.bootstrap.knowledge import KnowledgeWorkflow
from leornian.bootstrap.learning_evidence import LearningEvidenceWorkflow, profiles_in
from leornian.entrypoints.api import create_app
from leornian.modules.learning.contracts import GoalInput
from leornian.modules.learning.profile_contracts import UpdateNodeLearningProfile
from leornian.modules.tutor.contracts import PlanningInput
from leornian.modules.tutor.teaching_style import TeachingStyle


def test_teaching_preferences_follow_the_course_subject_and_latest_correction(
    database, session, workflow, lesson_setup,
):
    tutor, settings, plan, *_ = lesson_setup
    tutor.confirm_plan(session.token, plan.id, 1)
    client = TestClient(create_app(settings))
    client.headers["Authorization"] = "Bearer " + session.token
    path = "/v1/teaching-style/detail"
    course = f"?plan_id={plan.id}"
    short = {"expected_revision": 0, "choice": "先给简短回答"}
    detailed = {"expected_revision": 0, "choice": "逐步展开讲解"}
    assert client.put(path, json=short).is_success
    assert client.put(path + "?subject=language", json=detailed).is_success
    assert client.put(path + course, json=short).is_success

    def live(subject, plan_id):
        with database.transaction(snapshot=True) as conn:
            return TeachingStyle(conn).applicable(
                session.actor, datetime.now(UTC), subject, plan_id,
            )[0]

    assert live("language", plan.id)["scope"] == f"course:{plan.id}"
    assert live("language", uuid4())["choice"] == detailed["choice"]
    assert live("science", uuid4())["scope"] == "global"
    assert client.put(path + course, json={"expected_revision": 1, "choice": ""}).is_success
    assert live("language", plan.id)["choice"] == detailed["choice"]
    assert len(client.get("/v1/teaching-style?history=true").json()) == 1
    other = {"Authorization": "Bearer " + workflow.create_session("Other learner").token}
    assert client.get("/v1/teaching-style" + course, headers=other).status_code == 404
    assert client.put(path + course, json=detailed, headers=other).status_code == 404


def test_node_help_and_reflection_belong_to_one_confirmed_course_revision(
    database, session, workflow, lesson_setup,
):
    tutor, settings, plan, _, conversation, document = lesson_setup
    client = TestClient(create_app(settings))
    path = f"/v1/plan-revisions/{plan.latest.id}/learning-profile"
    url = f"{path}/paths"
    assert client.get(path).status_code == 401
    client.headers["Authorization"] = "Bearer " + session.token
    assert client.get(path).status_code == 404
    tutor.confirm_plan(session.token, plan.id, 1)
    original = client.get(path).json()["nodes"][0]
    assert original["version"] == 0 and original["help_policy"] == "adaptive"
    assert all(not part["evidence"] for part in original["dimensions"])
    data = {
        "expected_version": 0, "help_policy": "A1",
        "reflection": {
            "decision": "我选择先读目录", "verification": "核对空目录", "assistance": "A0",
        },
    }
    with ThreadPoolExecutor(max_workers=2) as pool:
        writes = list(pool.map(lambda _: client.put(url, json=data), range(2)))
    assert [w.status_code for w in writes] == [200, 200]
    saved = writes[0].json()
    assert saved == writes[1].json() == client.get(path).json()["nodes"][0]
    assert saved["version"] == 1 and saved["reflection"] == data["reflection"]
    progress, independent, collaboration, outcome = saved["dimensions"]
    assert not progress["evidence"] and not independent["evidence"]
    assert {r["source"] for r in collaboration["evidence"]} == {"agreement", "reflection"}
    assert [r["source"] for r in outcome["evidence"]] == ["reflection"]
    with database.transaction(snapshot=True) as connection:
        assert profiles_in(connection).teaching_preferences(
            session.actor, plan.id, 1, "paths",
        ) == {}
    assert client.put(url, json={**data, "help_policy": "A3"}).status_code == 409
    assert client.put(url, json={**data, "help_policy": "A6"}).status_code == 422
    assert client.put(f"{path}/wrong", json=data).status_code == 404
    other = {"Authorization": "Bearer " + workflow.create_session("Other learner").token}
    assert client.get(path, headers=other).status_code == 404
    assert client.put(url, headers=other, json=data).status_code == 404

    request = tutor.submit_plan(
        session.token, conversation.id, str(uuid4()),
        PlanningInput(text="Revise the route", expected_revision=1),
    )
    execute(tutor, settings, request.run_id, {**document, "title": "Revised course"})
    updated = client.put(url, json={
        "expected_version": 1, "help_policy": "adaptive", "reflection": None,
    }).json()
    assert updated["version"] == 2 and updated["reflection"] is None
    newer = tutor.confirm_plan(session.token, plan.id, 2).active
    assert client.get(path).json()["nodes"][0] == updated
    assert client.put(url, json=data).status_code == 409
    assert client.get(f"/v1/plan-revisions/{newer.id}/learning-profile").json()["nodes"] == [
        original,
    ]
    assert client.delete(f"/v1/goals/{plan.goal_id}").status_code == 200
    assert client.get(path).status_code == 404


def test_assessment_evidence_keeps_training_separate_from_independent_checks(
    database, session, gate_setup,
):
    gates, _, (_, _, _, plan, _) = gate_setup
    practice(session, gate_setup)
    gate = prepare(database, session, gate_setup)
    gates.start(session.token, gate.id)
    service = LearningEvidenceWorkflow(database)
    before = service.profile(session.token, plan.latest.id)
    _, independent, _, outcome = before.nodes[0].dimensions
    assert not independent.evidence and len(outcome.evidence) == 2
    assert "correct_key" not in before.model_dump_json()
    gates.submit(session.token, gate.id, str(uuid4()), submit_data())
    after = service.profile(session.token, plan.latest.id)
    _, independent, _, outcome = after.nodes[0].dimensions
    assert [event.receipt_id for event in independent.evidence] == [gate.id]
    assert len(outcome.evidence) == 3
    assert "1 次通过" in independent.summary


@pytest.mark.parametrize("supply_setup", [{
    "curriculum": {"basis": "model_knowledge", "texts": [], "learning_design": {
        "outcome": "Predict the result of a loop", "mode": "systematic", "framework": "concept",
    }},
    "competencies": [{
        "name": "Predict iteration", "depth": 3, "priority": "core",
        "responsibility": "independent", "evidence": "Explain an empty input.",
    }],
}], indirect=True)
def test_prior_gate_guides_a_new_course_without_granting_credit_or_replaying_private_data(
    database, workflow, session, gate_setup,
):
    gates, _, (_, tutor, settings, plan, source) = gate_setup
    practice(session, gate_setup)
    gate = prepare(database, session, gate_setup)
    gates.start(session.token, gate.id)
    gates.submit(session.token, gate.id, str(uuid4()), submit_data())

    def related_course(title):
        job = workflow.submit(session.token, str(uuid4()), GoalInput(title=title))
        with database.transaction() as connection:
            event = connection.execute(
                "SELECT event_id FROM platform.outbox WHERE job_id=%s", (job.job_id,),
            ).fetchone()
        workflow.process_goal(event["event_id"])
        goal_id = workflow.job(session.token, job.job_id).result_ref
        discussion = tutor.conversation(session.token, goal_id)
        task = tutor.submit_plan(
            session.token, discussion.id, str(uuid4()),
            PlanningInput(text="Apply iteration in a new example", expected_revision=0),
        )
        document = plan.latest.document.model_dump(mode="json")
        document["title"] = title
        document["assumptions"] = ["Use a Python list for the exercise."]
        document["nodes"][0]["source_refs"] = []
        execute(tutor, settings, task.run_id, document)
        draft = next(p for p in workflow.snapshot(session.token).plans if p.goal_id == goal_id)
        return tutor.confirm_plan(session.token, draft.id, 1)

    new = related_course("Apply iteration")
    revision = new.active
    profile = LearningEvidenceWorkflow(database)
    node = profile.profile(session.token, revision.id).nodes[0]
    assert node.prior_evidence[0].receipt_id == gate.id
    assert node.prior_evidence[0].status == "prior_gate_pass"
    assert all(not part.evidence for part in node.dimensions)
    with database.transaction() as connection:
        profiles = profiles_in(connection)
        advice = profiles.teaching_preferences(session.actor, new.id, 1, "loops")
        assert advice == {"prior_evidence": [{
            "dimension": "concept", "competency": "Predict iteration", "status": "prior_gate_pass",
        }]}
        # The later negative signal can come from the current course itself.
        profiles.failed_checks = lambda actor: [{
            "plan_id": new.id, "plan_revision": 1, "node_key": "loops",
            "id": uuid4(), "dimension": "concept", "completed_at": datetime.now(UTC),
        }]
        conflict = profiles.teaching_preferences(session.actor, new.id, 1, "loops")
        assert conflict["prior_evidence"][0]["status"] == "needs_recheck"
    update = UpdateNodeLearningProfile(
        expected_version=0, help_policy="adaptive", reflection=None, disputed_prior=[gate.id],
    )
    disputed = profile.update_node(session.token, revision.id, "loops", update)
    assert disputed.disputed_prior == [gate.id]
    assert disputed.prior_evidence == node.prior_evidence
    third = related_course("Another application")
    visible = profile.profile(session.token, third.active.id).nodes[0]
    assert visible.prior_evidence[0].receipt_id == gate.id
    with database.transaction() as connection:
        profiles = profiles_in(connection)
        assert profiles.teaching_preferences(session.actor, new.id, 1, "loops") == {}
        assert profiles.teaching_preferences(session.actor, third.id, 1, "loops") == {}
    disabled = profile.update_node(session.token, revision.id, "loops", update.model_copy(
        update={"expected_version": 1, "use_prior": False, "disputed_prior": []},
    ))
    assert not disabled.use_prior
    with database.transaction() as connection:
        assert profiles_in(connection).teaching_preferences(session.actor, new.id, 1, "loops") == {}
    profile.update_node(session.token, revision.id, "loops", update.model_copy(
        update={"expected_version": 2, "use_prior": True, "disputed_prior": []},
    ))
    with database.transaction() as connection:
        profiles = profiles_in(connection)
        assert profiles.teaching_preferences(session.actor, new.id, 1, "loops") == advice
        assert profiles.teaching_preferences(session.actor, third.id, 1, "loops") == advice
        connection.execute(
            "UPDATE learning.review_cards SET last_rating='again' WHERE source_receipt=%s",
            (gate.id,),
        )
    assert profile.profile(session.token, revision.id).nodes[0].prior_evidence[0].status == (
        "needs_recheck"
    )
    KnowledgeWorkflow(database).revoke(session.token, source.id, 1)
    assert not profile.profile(session.token, revision.id).nodes[0].prior_evidence
    workflow.delete_goal(session.token, plan.goal_id)
    assert not profile.profile(session.token, revision.id).nodes[0].prior_evidence


@pytest.mark.parametrize("supply_setup", [{
    "curriculum": {
        "basis": "model_knowledge", "texts": [], "technologies": [{"name": "Java"}],
        "project": {"title": "Import", "outcome": "Handle invalid rows."},
        "learning_design": {
            "outcome": "Explain exception paths", "mode": "capability", "framework": "engineering",
        },
    },
    "competencies": [{
        "name": "Java exceptions", "depth": 2, "priority": "core",
        "definition_id": "engineering.exceptions", "definition_version": "1",
        "responsibility": "independent", "evidence": "Explain an invalid row.",
    }],
}], indirect=True)
def test_versioned_transfer_uses_related_decisions_only_as_recheck_clues(
    database, session, gate_setup,
):
    gates, _, (_, _, _, plan, source) = gate_setup
    practice(session, gate_setup)
    gate = prepare(database, session, gate_setup)
    gates.start(session.token, gate.id)
    gates.submit(session.token, gate.id, str(uuid4()), submit_data())
    document = plan.latest.document.model_dump(mode="json")
    curriculum, node = document["curriculum"], document["nodes"][0]
    target = node["competencies"][0]
    target["name"] = "处理导入异常"
    revision_id = uuid4()

    def prior():
        with database.transaction() as connection:
            return profiles_in(connection).prior_evidence(
                session.actor, revision_id, curriculum, [node],
            ).get("loops", [])

    assert prior()[0].status == "prior_gate_pass"
    target["responsibility"] = "collaborate"
    assert prior()[0].status == "needs_recheck"
    target["responsibility"] = "independent"
    curriculum["technologies"] = [{"name": "Python"}]
    assert prior()[0].status == "needs_recheck"
    assert "技术" in prior()[0].detail
    target["definition_id"] = "engineering.resilience"
    assert prior()[0].status == "needs_recheck"
    assert "迁移" in prior()[0].detail
    target["definition_id"] = "local.exceptions"
    assert not prior()
    target["definition_id"] = "engineering.exceptions"
    KnowledgeWorkflow(database).revoke(session.token, source.id, 1)
    assert not prior()
