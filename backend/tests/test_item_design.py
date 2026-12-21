import json
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest
from test_item_supply import (
    authored_reply,
    blind,
    document,
    finish,
    request_data,
    review,
    run_model,
    stages,
)
from test_item_supply import supply_setup as supply_setup
from test_practice_supply_tools import finish_teaching, practice_turn, supply_args, tool

from leornian.agent_runtime.gateway import ChatCompletionsGateway
from leornian.agent_runtime.loop import AgentLoop
from leornian.bootstrap.automatic_supply import AutomaticSupply
from leornian.modules.item_bank.authorship import (
    affected_slots,
    assemble,
    author_submission,
    indexed,
    initial_scope,
    instantiate,
)
from leornian.modules.item_bank.generation_contracts import (
    AuthorSubmission,
    ContextVariant,
    QuestionFeedback,
    ThresholdVariant,
)
from leornian.modules.item_bank.practice_pool import PracticePool, needs_practice
from leornian.modules.item_bank.quality import needs_review
from leornian.modules.item_bank.supply import Packs
from leornian.modules.item_bank.supply_contracts import (
    SLOTS,
    ChoiceInput,
    PackDocument,
    ReviewDocument,
)
from leornian.shared_kernel.errors import BusinessError


def test_compact_choice_options_and_sources_are_resolved_before_blind_review(
    database, supply_setup, session,
):
    supply, tutor, settings, plan, source = supply_setup
    accepted = supply.submit(session.token, plan.id, str(uuid4()), request_data())
    original = document(source)
    compact = deepcopy(original)
    for item in compact["items"]:
        item["source_refs"] = [1]
        item["options"] = [option["text"] for option in item["options"]]
    run_model(tutor, settings, accepted.run_id, compact)
    with database.transaction(snapshot=True) as connection:
        row = Packs(connection).row(session.actor, accepted.pack_id)
        assert row["status"] == "blind_solving"
        assert row["document"]["items"] == original["items"]
    submission = authored_reply(compact, {"base_pack_id": None, "write_slots": SLOTS})
    submission["items"][0]["source_refs"] = [0]
    with pytest.raises(ValueError, match="frozen pack"):
        author_submission(json.dumps(submission), original["items"][0]["source_refs"])


@pytest.mark.parametrize("repair", [None, "invalid", "truncated"])
def test_small_reasoning_budget_commits_training_before_requesting_independent_choices(
    database, supply_setup, session, repair,
):
    supply, tutor, settings, plan, source = supply_setup
    accepted = supply.submit(session.token, plan.id, str(uuid4()), request_data())
    original = document(source)
    observed = []

    def respond(request):
        context = json.loads(json.loads(request.content)["messages"][1]["content"])
        observed.append(context)
        task = context["author_task"]
        items = [item for item in original["items"] if item["slot"] in task["write_slots"]]
        answer = authored_reply({"items": items}, task)
        if repair == "invalid" and len(observed) == 2:
            answer["items"] = []
        truncated = repair == "truncated" and len(observed) == 2
        return httpx.Response(200, json={"choices": [{
            "message": {"role": "assistant", "content": json.dumps(answer)},
            "finish_reason": "length" if truncated else "stop",
        }]})

    budget = replace(settings, model_thinking="enabled", model_max_output_tokens=4096,
                     model_context_tokens=64000)
    loop = AgentLoop(tutor, ChatCompletionsGateway(budget, httpx.MockTransport(respond)))
    loop.run(accepted.run_id)
    if repair:
        assert supply.get(session.token, accepted.pack_id).status == "failed"
        supply.repair_stage(session.token, accepted.pack_id)
        loop.run(accepted.run_id)
        if repair == "truncated":
            assert [c["author_task"]["write_slots"] for c in observed[2:]] == [
                ["assessment_1"], ["assessment_2"],
            ]
            assert len(observed[-1]["completed_choice_batch"]["items"]) == 4
        else:
            assert len(observed) == 3 and observed[2] == observed[1]
    assert [c["author_task"]["write_slots"] for c in observed[:2]] == [
        ["practice_1", "practice_2", "remediation_1"], ["assessment_1", "assessment_2"],
    ]
    assert len(observed[1]["completed_choice_batch"]["items"]) == 3
    with database.transaction(snapshot=True) as connection:
        row = Packs(connection).row(session.actor, accepted.pack_id)
        assert row["status"] == "blind_solving"
        assert row["document"]["items"] == original["items"]


def test_truncated_response_pack_recovers_in_source_bound_batches(database, supply_setup, session):
    from evaluations.generation_study import fixed_submission, generation_cases, pack_request

    supply, tutor, settings, plan, source = supply_setup
    case = generation_cases()["math_data"]
    request = pack_request(case, fixed=True).model_copy(update={"node_key": "loops"})
    accepted = supply.submit(session.token, plan.id, str(uuid4()), request)
    observed = []

    def respond(request):
        context = json.loads(json.loads(request.content)["messages"][1]["content"])
        task = context["author_task"]
        observed.append(task["write_slots"])
        answer = fixed_submission(case, "correct", source.id, task)
        return httpx.Response(200, json={"choices": [{
            "message": {"role": "assistant", "content": json.dumps(answer)},
            "finish_reason": "length" if len(observed) == 1 else "stop",
        }]})

    transport = httpx.MockTransport(respond)
    AgentLoop(tutor, ChatCompletionsGateway(settings, transport)).run(accepted.run_id)
    assert supply.get(session.token, accepted.pack_id).status == "failed"
    supply.repair_stage(session.token, accepted.pack_id)
    budget = replace(settings, model_thinking="enabled", model_max_output_tokens=4096,
                     model_context_tokens=64000)
    AgentLoop(tutor, ChatCompletionsGateway(budget, transport)).run(accepted.run_id)
    assert observed == [
        list(SLOTS), ["practice_1", "practice_2", "remediation_1"],
        ["assessment_1", "assessment_2"],
    ]
    with database.transaction(snapshot=True) as connection:
        row = Packs(connection).row(session.actor, accepted.pack_id)
        assert row["status"] == "blind_solving"
        assert set(indexed(row["document"]["items"])) == set(SLOTS)


def test_feedback_revises_only_reported_slot_and_keeps_old_answers(database, supply_setup, session):
    supply, tutor, settings, plan, source = supply_setup
    first = supply.submit(session.token, plan.id, str(uuid4()), request_data(automatic=True))
    finish(database, supply_setup, first)
    automatic = AutomaticSupply(database, settings)
    assert automatic.advance(first.pack_id) == 1
    issue = QuestionFeedback(slot="practice_1", category="ambiguous", comment="Missing inputs")
    with pytest.raises(BusinessError, match="delivered"):
        supply.quality(session.token, first.pack_id, issue)
    supply.practice(session.token, first.pack_id)
    answer = ChoiceInput(slot=issue.slot, selected_key="B")
    key = str(uuid4())
    original = supply.answer(session.token, first.pack_id, key, answer)
    result = supply.quality(session.token, first.pack_id, issue)
    assert [s.slot for s in result] == ["practice_1", "practice_2"]
    assert result[0].first_independent_correct is False
    assert result[0].error_types == ["wrong_choice"] and result[0].review_requested
    assert result[1].first_independent_correct is None
    assert supply.quality(session.token, first.pack_id, issue) == result
    assert automatic.advance(first.pack_id) == 1
    with database.transaction() as conn:
        child = conn.execute("SELECT * FROM item_bank.packs WHERE predecessor_id=%s",
                             (first.pack_id,)).fetchone()
    assert child["author_scope"]["slots"] == [issue.slot]
    change = document(source)["items"][0]
    change["prompt"] = "For the integer list [2, 3], what is the first element?"
    observed = []
    run_model(tutor, settings, stages(database, child["id"])[0]["run_id"],
              {"items": [change]}, observed.append)
    task = json.loads(observed[0]["messages"][1]["content"])
    report, = task["learner_feedback"]
    assert report.pop("learning_evidence")["first_independent_correct"] is False
    assert report == issue.model_dump()
    assert task["author_task"]["base_pack_id"] == str(first.pack_id)
    observed.clear()
    finish(database, supply_setup, SimpleNamespace(pack_id=child["id"]),
           observe=lambda role, wire: observed.append((role, wire)))
    assert len(observed) == 7
    assert "blueprints" not in json.dumps(observed[0])
    for _, wire in observed[1:]:
        data = json.loads(wire["messages"][1]["content"])
        assert len(data["candidate"]["items"]) == len(data["blueprints"]) == 5
        baseline = data["revision_baseline"]
        assert baseline["unchanged_slots"] == list(SLOTS[1:])
        assert [item["slot"] for item in baseline["document"]["items"]] == ["practice_1"]
        assert "bound_source_references" in data["host_checks"]
    assert automatic.advance(child["id"]) == 1
    assert supply.answer(session.token, first.pack_id, key, answer) == original
    assert supply.quality(session.token, first.pack_id)[0].revised_in == child["id"]
    assert supply.generation(session.token, child["id"]).reused_slots == list(SLOTS[1:])


def test_assessment_answer_shown_in_another_prompt_is_located_before_review():
    pack = document(SimpleNamespace(id=uuid4()))
    items = indexed(pack["items"])
    expression = "[limit - n for n in stock if n < limit]"
    items["assessment_1"]["options"][0]["text"] = expression
    items["assessment_2"]["prompt"] = "Evaluate " + expression
    assert Packs.assessment_overlaps({"kind": "choice", "document": pack}) == [
        {"answer_slot": "assessment_1", "shown_in": "assessment_2", "field": "prompt"},
    ]
    items["remediation_1"]["explanation"] = "Use " + expression
    items["practice_1"]["options"][1]["text"] = expression
    assert {entry["field"] for entry in Packs.assessment_overlaps({
        "kind": "choice", "document": pack,
    })} == {"prompt", "option_B", "explanation"}


def test_leaked_decision_can_be_rechecked_without_rewriting_the_sound_question():
    report = review()
    report["assessment_independence"] = "revise"
    report["items"][2].update(verdict="revise", repair_slots=["practice_2"],
                              related_slots=["practice_2", "assessment_2"])
    checked = ReviewDocument.model_validate(report)
    assert not checked.passed
    stages = [{"role": "technical", "result": checked.model_dump(mode="json")}]
    assert affected_slots({}, stages, [], None, None, []) == ["practice_2"]
    assert affected_slots({}, stages, ["assessment_2"], None, None, []) == [
        "practice_2", "assessment_2",
    ]
    report["items"][2]["verdict"] = "pass"
    with pytest.raises(ValueError):
        ReviewDocument.model_validate(report)


def test_blind_ambiguity_blocks_even_if_best_guess_matches_gold():
    pack = {"kind": "choice", "document": document(SimpleNamespace(id=uuid4()))}
    answers = blind()
    store = Packs(None)
    assert store.blind_passed(pack, answers)
    answers["answers"][2]["ambiguity"] = "A and B both satisfy the stated domain."
    assert not store.blind_passed(pack, answers)
    stages = [{"role": "blind", "result": answers}]
    assert store.blind_mismatches(pack, stages) == ["assessment_1"]


def test_unseen_practice_prioritizes_matching_misconception_until_independent_transfer():
    signals = {"first_independent_correct": None, "hint_levels": [1], "outcomes": ["passed"],
               "answer_revealed": False, "independent_transfer": []}
    assert needs_practice(signals)
    assert not needs_practice({**signals, "independent_transfer": [False, True]})
    assert needs_practice({**signals, "independent_transfer": [True, False]})
    assert not needs_practice({**signals, "hint_levels": [], "outcomes": ["error"]})
    needs = {"bounds": {"equality"}}
    assert PracticePool.priority({"skill": "Bounds", "misconception": "Equality"}, needs) == 0
    assert PracticePool.priority({"skill": "Bounds", "misconception": "Sign"}, needs) == 1
    assert PracticePool.priority({"skill": "Hashing"}, needs) == 2


def test_independence_repair_uses_each_reviewers_named_and_linked_assessments():
    report = review()
    report["assessment_independence"] = "revise"
    report["items"][3]["verdict"] = "revise"
    stages = [{"role": "curriculum", "result": report}]
    assert affected_slots({}, stages, [], None, None, []) == ["assessment_2"]
    report["items"][3]["related_slots"] = ["practice_1"]
    assert affected_slots({}, stages, [], None, None, []) == ["practice_1", "assessment_2"]
    unlocalized = {**review(), "assessment_independence": "revise"}
    stages.append({"role": "adversarial", "result": unlocalized})
    assert affected_slots({}, stages, [], None, None, []) == [
        "practice_1", "assessment_1", "assessment_2",
    ]


def test_slot_patch_rejects_wrong_parent_extras_and_incomplete_blueprints():
    data = document(SimpleNamespace(id=uuid4()))
    base = {"id": uuid4(), "document": data, "blueprints": {}}
    row = {"author_scope": initial_scope(base["id"], SLOTS[:1]),
           "practice_target": None, "kind": "choice"}
    reply = authored_reply({"items": data["items"][:1]}, {
        "base_pack_id": base["id"], "write_slots": SLOTS[:1],
    })
    for override in ({"base_pack_id": uuid4()}, {"items": data["items"]},
                     {"blueprints": reply["blueprints"] * 2}):
        with pytest.raises(ValueError):
            assemble(row, PackDocument, AuthorSubmission(**{**reply, **override}), base, set())


def test_difficulty_feedback_needs_corroborating_attempts_and_hint_evidence():
    signals = {"first_independent_correct": False, "outcomes": ["not_passed", "not_passed"],
               "hint_levels": [1], "independent_transfer": []}
    assert needs_review("too_hard", signals)
    for change in ({"first_independent_correct": None}, {"outcomes": ["not_passed", "error"]},
                   {"hint_levels": []}, {"independent_transfer": [True]}):
        assert not needs_review("too_hard", {**signals, **change})
    assert not needs_review("helpful", signals)


def variant_pack(source):
    reply = authored_reply(document(source), {"base_pack_id": None, "write_slots": SLOTS})
    for index in range(2):
        item = reply["items"][index]
        item.update(
            prompt=f"List {index}: count entries in {{{{values}}}} less than {{{{threshold}}}}.",
            explanation="The count is {{count}}.", correct_key="B",
            options=[{"key": key, "text": str(n)} for n, key in enumerate("ABCD")],
        )
        if index:
            item["options"][-1]["text"] = "4"
        reply["blueprints"][index]["variant"] = {
            "comparison": "lt", "values": [1, 2, 3], "thresholds": [2, 3],
        }
    return reply


def test_variant_domain_requires_equality_and_checked_key_and_never_targets_formal():
    reply = variant_pack(SimpleNamespace(id=uuid4()))
    template = reply["items"][0]
    rule = reply["blueprints"][0]["variant"]
    with pytest.raises(ValueError):
        ThresholdVariant(**{**rule, "thresholds": [0, 2]})
    with pytest.raises(ValueError):
        instantiate({**template, "slot": "assessment_1"}, ThresholdVariant(**rule), set())
    with pytest.raises(ValueError):
        instantiate({**template, "correct_key": "A"}, ThresholdVariant(**rule), set())


def test_context_variation_changes_only_the_public_label_and_stops_at_exhaustion():
    template = {"question": {"slot": "practice_1", "prompt": "{{context}}的订单数？"},
                "answer": {"response": {"type": "prediction", "text": "4"}}}
    rule = ContextVariant(labels=["北港", "东岸"])
    rendered, label = instantiate(template, rule, {"北港的订单数？"})
    assert label == "东岸" and rendered["question"]["prompt"] == "东岸的订单数？"
    assert rendered["answer"] == template["answer"]
    assert instantiate(template, rule, {"北港的订单数？", "东岸的订单数？"}) is None


def test_tutor_reuses_unseen_skill_then_instantiates_only_exposed_practices(
    database, supply_setup, session,
):
    supply, tutor, settings, plan, source = supply_setup
    first = supply.submit(session.token, plan.id, str(uuid4()), request_data())
    reply = variant_pack(source)
    run_model(tutor, settings, first.run_id, reply)
    answers = blind()
    for answer in answers["answers"][:2]:
        answer["selected_key"] = "B"
    run_model(tutor, settings, supply.get(session.token, first.pack_id).pending_run_id, answers)
    finish(database, supply_setup, first)
    supply.publish(session.token, first.pack_id)
    scope = practice_turn(database, session, supply_setup)
    args = supply_args("choice", target={"skill": "iteration", "difficulty": 2})
    result = tool(database, scope, "request_learning_practice_supply", args)
    assert result["status"] == "available" and result["pack_id"] == str(first.pack_id)
    assert tool(database, scope, "request_learning_practice_supply", args) == result
    listing = "list_learning_artifact_candidates"
    assert not tool(database, scope, listing, {"target": {"skill": "other"}})["items"]
    result = tool(database, scope, listing, {"limit": 1, "target": args["target"]})
    assert result["next_before"] is None
    candidates = result["items"]
    assert len(candidates) == 2 and "blueprints" not in json.dumps(candidates)
    assert len(supply.practice(session.token, first.pack_id).questions) == 2
    assert not tool(database, scope, listing, {})["items"]
    queued = tool(database, scope, "request_learning_practice_supply",
                  {**args, "command_key": "fresh-after-exposure"})
    assert queued["status"] == "accepted"
    pack_id = UUID(queued["pack_id"])
    assert finish_teaching(scope, session).status == "accepted"
    automatic = AutomaticSupply(database, scope[1])
    assert automatic.advance(pack_id) == 1
    assert [stage["role"] for stage in stages(database, pack_id)] == ["blind"]
    followup = deepcopy(answers)
    for answer in followup["answers"][:2]:
        answer["selected_key"] = "C"
    observed = []
    run_model(tutor, settings, stages(database, pack_id)[0]["run_id"], followup, observed.append)
    assert "thresholds" not in json.dumps(observed)
    finish(database, supply_setup, SimpleNamespace(pack_id=pack_id))
    assert automatic.advance(pack_id) == 1
    with database.transaction() as conn:
        parent = Packs(conn).row(session.actor, first.pack_id)
        current = Packs(conn).row(session.actor, pack_id)
        old, new = (indexed(p["document"]["items"]) for p in (parent, current))
        for slot in SLOTS[:2]:
            assert new[slot]["correct_key"] == "C" and old[slot]["correct_key"] == "B"
            assert parent["blueprints"][slot]["family"] == current["blueprints"][slot]["family"]
        assert all(old[slot] == new[slot] for slot in SLOTS[2:])
        assert not Packs(conn).transfer_candidates(session.actor, parent, SLOTS[:1], [], [])
