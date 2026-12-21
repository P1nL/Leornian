from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from test_concept_gates import gate_setup as gate_setup
from test_concept_gates import practice, prepare, submit_data
from test_generated_lessons import execute
from test_item_supply import supply_setup as supply_setup

from leornian.bootstrap.handbook import CourseMemory
from leornian.entrypoints.api import create_app
from leornian.modules.learning.target_results import course_acceptance
from leornian.modules.tutor.teaching_skills import node_skill, teaching_method


def goal(name, verification, responsibility="independent"):
    return {
        "name": name, "priority": "core", "depth": 3, "responsibility": responsibility,
        "evidence": "Use an example with zero elements.",
        "task": {
            "scenario": "Review a generated loop.", "criteria": "Predict zero iterations.",
            "learner": "Decide how to check the example.", "verification": verification,
            **({"ai": "Implement the loop."} if responsibility != "independent" else {}),
        },
    }


def course(*skills):
    return {
        "curriculum": {
            "basis": "model_knowledge", "texts": [], "learning_design": {
                "outcome": "Explain an iteration boundary", "mode": "systematic",
                "framework": "concept",
            },
        },
        "competencies": list(skills),
    }


@pytest.mark.parametrize("supply_setup", [course(
    {**goal("Iteration", "concept"), "definition_id": "concept.application",
     "definition_version": "1"},
    goal("Boundary", "concept", "supervise"),
)], indirect=True)
def test_gate_certifies_only_the_decision_verified_by_curriculum(
    monkeypatch, database, session, supply_setup, request,
):
    import test_concept_gates
    from test_item_supply import finish

    def checked(*args):
        finish(*args, covered_targets=["Iteration"])

    monkeypatch.setattr(test_concept_gates, "finish", checked)
    setup = request.getfixturevalue("gate_setup")
    gates, _, (_, _, settings, plan, _) = setup
    practice(session, setup)
    gate = prepare(database, session, setup)
    gates.start(session.token, gate.id)
    gates.submit(session.token, gate.id, str(uuid4()), submit_data())
    client = TestClient(create_app(settings))
    client.headers["Authorization"] = "Bearer " + session.token
    result = client.get(f"/v1/plan-revisions/{plan.latest.id}/learning-profile").json()
    acceptance = result["acceptance"]
    assert acceptance["status"] == "pending"
    checked, unknown = acceptance["criteria"]
    assert checked["status"] == "met" and checked["receipt_id"] == str(gate.id)
    assert unknown["status"] == "pending" and not unknown["receipt_id"]
    with database.transaction() as conn:
        checks = CourseMemory.planning_checks(conn, session.actor, "应用概念作出预测")
        assert len(checks) == 1 and checks[0]["receipt"] == str(gate.id)
        assert checks[0]["definition_id"] == "concept.application"
        CourseMemory.require_planning_checks(conn, session.actor, checks)
        assert not CourseMemory.planning_checks(conn, session.actor, "一门无关的课")


@pytest.mark.parametrize("supply_setup", [course(goal("Iteration", "outcome", "delegate"))],
                         indirect=True)
def test_delegated_delivery_can_finish_without_granting_independent_credit(
    session, supply_setup, workflow,
):
    _, tutor, settings, plan, _ = supply_setup
    client = TestClient(create_app(settings))
    client.headers["Authorization"] = "Bearer " + session.token
    path = f"/v1/plans/{plan.id}/portfolio/versions"
    profile = f"/v1/plan-revisions/{plan.latest.id}/learning-profile"
    draft = {
        "plan_revision": 1, "node_key": "loops", "parent_version_id": None,
        "title": "Loop review", "content": "An empty list causes zero iterations.",
        "assistance": "ai_assisted", "scope": "simulation",
    }

    def post(url, payload):
        response = client.post(url, json=payload, headers={"Idempotency-Key": str(uuid4())})
        response.raise_for_status()
        return response.json()

    first = post(path, draft)
    url = f"/v1/portfolio/versions/{first['id']}/review"
    review = post(url, {"level": "course"})
    assert client.get(profile).json()["acceptance"]["status"] == "pending"
    execute(tutor, settings, UUID(review["run_id"]), {
        "summary": "Correct empty case", "next_step": "Check a single element.",
        "checks": [
            {"index": index, "verdict": "met", "evidence": "zero iterations",
             "feedback": "The empty input produces no iterations."} for index in (1, 2)
        ],
    })
    result = client.get(profile).json()
    assert result["acceptance"]["status"] == "complete"
    criterion, = result["acceptance"]["criteria"]
    assert criterion["version_id"] == first["id"]
    assert not result["nodes"][0]["dimensions"][1]["evidence"]
    assert not workflow.snapshot(session.token).node_progress
    post(path, {**draft, "parent_version_id": first["id"], "content": "New version"})
    assert client.get(profile).json()["acceptance"]["status"] == "pending"


def test_legacy_and_unverified_assessments_do_not_acquire_target_results():
    old = goal("Iteration", "concept")
    del old["task"]["verification"]
    document = {"nodes": [{"key": "loops", "competencies": [old]}]}
    assert course_acceptance(document, {}, [], {}) is None
    old["task"]["verification"] = "concept"
    receipts = [{"kind": "concept_gate", "independent": True, "outcome": "passed"}]
    assert course_acceptance(document, {"loops": receipts}, [], {}).status == "pending"


@pytest.mark.parametrize("supply_setup", [course({
    **goal("Iteration", "outcome", "supervise"),
    "task": {**goal("Iteration", "outcome", "supervise")["task"],
             "transfer": "Validate a generated loop on an empty stream instead of a list."},
})], indirect=True)
def test_changed_context_requires_the_current_decision_test_and_ai_role(
    session, supply_setup, workflow,
):
    _, tutor, settings, plan, _ = supply_setup
    client = TestClient(create_app(settings))
    client.headers["Authorization"] = "Bearer " + session.token
    path = f"/v1/plans/{plan.id}/portfolio/versions"
    profile = f"/v1/plan-revisions/{plan.latest.id}/learning-profile"
    draft = {
        "plan_revision": 1, "node_key": "loops", "parent_version_id": None,
        "title": "Empty stream", "content": "An empty stream causes zero iterations.",
        "assistance": "ai_assisted", "scope": "simulation",
        "decisions": "I chose an empty stream.", "verification": "Count stayed at zero.",
        "assistance_details": "AI wrote the loop.",
    }
    findings = [
        {"index": i, "verdict": "met", "evidence": "zero iterations",
         "feedback": "The new input has no elements."} for i in (1, 2)
    ]
    findings[1].update(decision_evidence="empty stream", verification_evidence="not observed",
                       ai_evidence="AI wrote the loop")
    for expected in ("needs_review", "complete"):
        version = client.post(path, json=draft, headers={"Idempotency-Key": str(uuid4())}).json()
        receipt = client.post(
            f"/v1/portfolio/versions/{version['id']}/review", json={"level": "course"},
            headers={"Idempotency-Key": str(uuid4())},
        ).json()
        execute(tutor, settings, UUID(receipt["run_id"]), {
            "summary": "Checked the stream", "next_step": "Try two elements.", "checks": findings,
        })
        result = client.get(profile).json()
        assert result["acceptance"]["status"] == expected
        assert not result["nodes"][0]["dimensions"][1]["evidence"]
        assert not workflow.snapshot(session.token).node_progress
        draft["parent_version_id"] = version["id"]
        draft["content"] += " Count stayed at zero."
        findings[1]["verification_evidence"] = "Count stayed at zero"


@pytest.mark.parametrize("mode", ["guide", "co_create", "direct"])
def test_collaboration_preferences_preserve_method_and_answer_isolation(mode):
    data = {
        "confirmed_node": {"title": "Git 差异审查", "framework": "engineering"},
        "learning_memory": {"curriculum": {"learning_design": {"mode": "exam"}}},
    }
    preferences = {"version": 2, "collaboration_mode": mode, "help_policy": "adaptive"}
    skill = node_skill(preferences, data, {"required_learning_handle": "selection"}, "只给提示")
    assert skill["method"] == "engineering.git"
    assert "formal assessment" in teaching_method(skill)
    assert "resource" not in skill and "method" not in preferences
    data["learner_selected_passage"] = {"excerpt": "git diff"}
    assert node_skill(preferences, data, {})["method"] == "source_check"
