"""Run an isolated generation sample or blind-solve and review a fixed five-item pack."""

import argparse
import json
import math
import os
import sys
from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import get_args
from urllib.parse import urlsplit
from uuid import uuid4

from evaluations.python_debugging_live import calls_for, study_scripts, usage
from leornian.agent_runtime.gateway import ChatCompletionsGateway
from leornian.agent_runtime.loop import AgentLoop
from leornian.agent_runtime.usage_view import token_cost
from leornian.bootstrap.item_supply import ItemSupply
from leornian.bootstrap.knowledge import KnowledgeWorkflow
from leornian.bootstrap.services import GoalWorkflow
from leornian.bootstrap.tutor import TutorWorkflow
from leornian.modules.item_bank.authorship import indexed
from leornian.modules.item_bank.supply import Packs
from leornian.modules.item_bank.supply_contracts import REVIEW_ROLES, SLOTS, PackRequest
from leornian.modules.knowledge.contracts import AdmitSource, SourceInput
from leornian.modules.learning.contracts import GoalInput
from leornian.modules.tutor.contracts import PlanningInput
from leornian.platform.config import Settings
from leornian.platform.database import Database
from leornian.platform.model_contracts import ChatProtocol

CASES = Path(__file__).with_name("cache_generation.json")


def generation_cases():
    courses = study_scripts()
    cases = {}
    for batch, entries in json.loads(CASES.read_text(encoding="utf-8")).items():
        for case in entries:
            name = case["course"]
            course = courses[name]
            if name in cases or not 1 <= case["node"] <= len(course["nodes"]):
                raise ValueError(f"Invalid generation case: {name}")
            cases[name] = {
                **case, "batch": batch, "domain": course["domain"], "title": course["title"],
                "topic": course["nodes"][case["node"] - 1]["topic"],
            }
    return cases


def pack_request(case, predecessor_id=None, *, fixed=False):
    formats = None
    if case["kind"] == "response":
        formats = {slot: case["items"][slot]["response"]["type"] for slot in SLOTS[:2]}
    return PackRequest(
        expected_plan_revision=1, node_key=case["course"], kind=case["kind"],
        instruction=case["instruction"], response_formats=formats,
        target={"skill": case["skill"],
                "misconception": None if fixed else case["misconception"]},
        predecessor_id=predecessor_id, automatic=False,
    )


def fixed_pack(case, variant, source_id):
    """Materialize only the selected candidate. Labels stay outside the pack."""
    items = []
    defect = case["defect"]
    for slot in SLOTS:
        spec = dict(case["items"][slot])
        if variant == "defective" and slot == defect["slot"]:
            spec.update(defect["patch"])
        question = {
            "slot": slot, "title": spec.pop("title"), "prompt": spec.pop("prompt"),
            "source_refs": [{"source_id": str(source_id), "revision": 1}],
            "difficulty": spec.pop("difficulty", 1 if slot == "remediation_1" else 2),
        }
        explanation = spec.pop("explanation")
        for field in ("options", "items"):
            if field in spec:
                identifier = "key" if case["kind"] == "choice" else "id"
                question[field] = [
                    {identifier: key, "text": text} for key, text in spec.pop(field).items()
                ]
        if case["kind"] == "choice":
            items.append({**question, **spec, "explanation": explanation})
            continue
        response = spec.pop("response")
        answer = {"response": response, "explanation": explanation}
        if response["type"] == "line_review":
            answer["findings"] = [{"line": item["line"], "content": item["reason"]}
                                  for item in response["annotations"]]
        items.append({
            "question": {**question, **spec, "response_type": response["type"]}, "answer": answer,
        })
    return Packs.document_schema(case["kind"]).model_validate({"items": items})


def fixed_submission(case, variant, source_id, task):
    document = fixed_pack(case, variant, source_id).model_dump(mode="json")
    questions = indexed(document["items"])
    return {
        "base_pack_id": task["base_pack_id"],
        "items": [questions[slot] for slot in task["write_slots"]],
        "blueprints": [{
            "slot": slot, "skill": case["skill"], "objective": case["topic"][:120],
            "observable": "完成题面任务「" + case["items"][slot]["title"] + "」并给出可核对的作答",
            "misconception": case["misconceptions"].get(slot, case["misconception"]),
            "prerequisites": [],
            "independence": "根据当前题面独立判断，检查是否可直接套用其他题目的答案",
        } for slot in task["write_slots"]],
    }


def open_node(database, settings, case):
    from test_item_supply import run_model

    goals = GoalWorkflow(database)
    session = goals.create_session("Synthetic item study")
    job = goals.submit(session.token, str(uuid4()), GoalInput(title=case["title"]))
    with database.transaction(snapshot=True) as conn:
        event = conn.execute("SELECT event_id FROM platform.outbox WHERE job_id=%s",
                             (job.job_id,)).fetchone()
    goals.process_goal(event["event_id"])
    goal_id = goals.job(session.token, job.job_id).result_ref
    knowledge = KnowledgeWorkflow(database)
    source = knowledge.create(session.token, goal_id, str(uuid4()), SourceInput(
        title=case["topic"], excerpt=case["source"],
        source_url=f"https://fixture.invalid/{case['course']}",
    ))
    knowledge.admit(session.token, source.id, AdmitSource(
        expected_revision=1, valid_until=datetime.now(UTC) + timedelta(days=1),
    ))
    fixture = replace(
        settings, delivery_enabled=False, model_protocol="chat_completions", model_enabled=True,
        model_name="offline-fixture", model_api_key="offline-fixture",
        model_base_url="https://fixture.invalid", model_thinking="", model_stage_thinking="{}",
        # This fixture uses MockTransport; it has no provider destination to resolve.
        model_reasoning_effort="", model_network_guard=False,
        model_channel=Settings().model_channel,
    )
    tutor = TutorWorkflow(database, fixture)
    conversation = tutor.conversation(session.token, goal_id)
    plan_run = tutor.submit_plan(session.token, conversation.id, str(uuid4()), PlanningInput(
        text=case["topic"], expected_revision=0,
    ))
    run_model(tutor, fixture, plan_run.run_id, {
        "title": case["title"], "summary": case["topic"], "assumptions": [],
        "nodes": [{"key": case["course"], "title": case["topic"], "objective": case["topic"],
                   "estimated_minutes": 15, "prerequisite_keys": [],
                   "source_refs": [{"source_id": str(source.id), "revision": 1}]}],
    })
    plan, = goals.snapshot(session.token).plans
    tutor.confirm_plan(session.token, plan.id, plan.latest.revision)
    return session, plan.id, source.id, tutor, fixture


def complete_reviews(generation):
    reviews = {stage.role: stage for stage in generation.stages if stage.role in REVIEW_ROLES}
    if set(reviews) != set(REVIEW_ROLES) or any(
        stage.status != "succeeded" or set(stage.decisions) != set(SLOTS)
        or stage.independence is None
        for stage in reviews.values()
    ):
        return {}
    return reviews


def review_outcome(case, variant, generation):
    reviews = complete_reviews(generation)
    if not reviews:
        return "incomplete"
    passed = all(stage.independence == "supported"
                 and all(verdict == "pass" for verdict in stage.decisions.values())
                 for stage in reviews.values())
    if variant == "correct":
        return "accepted" if passed else "false_block"
    target = case["defect"]
    stage = reviews[target["role"]]
    if stage.decisions[target["slot"]] in {"revise", "reject"} or (
        stage.role == "adversarial" and stage.independence in {"revise", "reject"}
    ):
        return "target_block"
    return "false_accept" if passed else "other_block"


def review_metrics(case, variant, generation, stages, rates):
    """Attribute slot decisions to each independent role, without inferring semantic agreement."""
    reviews = complete_reviews(generation)
    if not reviews:
        return None
    rejected = {
        role: [slot for slot in SLOTS if review.decisions[slot] != "pass"]
        for role, review in reviews.items()
    }
    counts = Counter(slot for slots in rejected.values() for slot in slots)
    metrics = {}
    for stage in stages:
        role = stage["role"]
        if role not in reviews:
            continue
        calls = [call for call in stage["calls"] if call["dispatched_at"] is not None]
        reasoning = [call["tokens"].get("reasoning") for call in calls]
        waits = [(call.get("model_timing") or {}).get("duration_seconds") for call in calls]
        slots = rejected[role]
        independence = reviews[role].independence != "supported"
        result = {
            **usage(calls),
            "reasoning": sum(reasoning) if reasoning and None not in reasoning else None,
            "model_wait_seconds": sum(waits) if waits and None not in waits else None,
            "unique_slots": [slot for slot in slots if counts[slot] == 1],
            "shared_slots": [slot for slot in slots if counts[slot] > 1],
            "independence": reviews[role].independence,
        }
        if rates:
            result["estimated_cost"] = estimated_cost(calls, rates)
        if variant == "correct":
            result["blocked_baseline"] = bool(slots or independence)
        elif variant == "defective":
            result["flagged_target_slot"] = case["defect"]["slot"] in slots
        metrics[role] = result
    return metrics


def run_study(case, variant, gateway, output, *, revise=False, rates=None):
    from test_item_supply import run_model

    settings = gateway.settings
    target = urlsplit(settings.database_url)
    if target.hostname not in {"localhost", "127.0.0.1"} or target.path != "/leornian_test":
        raise ValueError("Only local leornian_test is accepted.")
    database = Database(settings.database_url)
    learner, plan_id, source_id, builder, fixture = open_node(database, settings, case)
    supply = ItemSupply(database, settings)
    tutor = TutorWorkflow(database, settings)
    loop = AgentLoop(tutor, gateway)
    report = {
        "case": case["course"], "domain": case["domain"], "batch": case["batch"],
        "variant": variant, "model": settings.model_name, "protocol": settings.model_protocol,
        "versions": [], "complete": False,
    }
    calls = []

    def save():
        report["usage"] = usage(calls)
        durations = [(call.get("model_timing") or {}).get("duration_seconds") for call in calls]
        report["model_wait_seconds"] = (
            sum(durations) if durations and None not in durations else None
        )
        if rates:
            report["rates_per_million"] = rates
            report["estimated_cost"] = estimated_cost(calls, rates)
        output.seek(0)
        json.dump(report, output, ensure_ascii=False, indent=2, default=str)
        output.truncate()
        output.flush()

    predecessor = None
    while True:
        accepted = supply.submit(learner.token, plan_id, str(uuid4()), pack_request(
            case, predecessor, fixed=variant != "generate",
        ))
        entry = {"pack": str(accepted.pack_id), "stages": []}
        report["versions"].append(entry)
        save()
        if variant != "generate":
            candidate = fixed_submission(case, variant, source_id, {
                "base_pack_id": None, "write_slots": SLOTS,
            })
            run_model(builder, fixture, accepted.run_id, candidate)
        pack = supply.get(learner.token, accepted.pack_id)
        if variant != "generate" and pack.pending_role != "blind":
            entry["status"] = "invalid_fixture"
            save()
            return report
        while pack.pending_run_id:
            stage = {"role": pack.pending_role, "run": str(pack.pending_run_id)}
            entry["stages"].append(stage)
            save()
            try:
                loop.run(pack.pending_run_id)
            finally:
                run = tutor.get(learner.token, pack.pending_run_id)
                receipts = calls_for(database, run.id)
                calls.extend(receipts)
                stage.update(status=run.status, error=run.error_code, calls=receipts)
                save()
            if run.status != "succeeded":
                return report
            pack = supply.get(learner.token, accepted.pack_id)
        entry.update(status=pack.status, blind_passed=pack.blind_passed,
                     passed_roles=pack.passed_roles)
        generation = supply.generation(learner.token, pack.id)
        entry["review_metrics"] = review_metrics(case, variant, generation, entry["stages"], rates)
        entry.update(authored_slots=generation.authored_slots, reused_slots=generation.reused_slots,
                     variant_slots=generation.variant_slots)
        if predecessor:
            with database.transaction(snapshot=True) as connection:
                packs = Packs(connection)
                before = indexed(packs.row(learner.actor, predecessor)["document"]["items"])
                after = indexed(packs.row(learner.actor, pack.id)["document"]["items"])
                retained = generation.reused_slots
                changed = [slot for slot in retained if before[slot] != after[slot]]
                entry["unrelated_changes"] = changed
                entry["unrelated_change_rate"] = len(changed) / len(retained) if retained else None
        save()
        if pack.status not in {"ready", "changes_required"}:
            return report
        if variant != "generate":
            report["review"] = review_outcome(case, variant, generation)
            if report["review"] == "incomplete":
                save()
                return report
            break
        if not revise or predecessor or pack.status != "changes_required":
            break
        predecessor = pack.id
    report["complete"] = True
    if pack.status == "ready":
        report["per_qualified_pack"] = usage(calls)
        if rates:
            report["per_qualified_pack"]["estimated_cost"] = estimated_cost(calls, rates)
    save()
    return report


def estimated_cost(calls, rates):
    """Use the operator's rates for plain input, cache reads, cache writes and output."""
    total = 0
    for call in calls:
        amount = token_cost(call["tokens"], rates)
        if amount is None:
            return None
        total += amount
    return total


def main():
    cases = generation_cases()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, choices=cases)
    parser.add_argument(
        "--variant", choices=("generate", "correct", "defective"), default="generate",
    )
    parser.add_argument("--revise", action="store_true", help="Sample one requested revision.")
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--protocol", choices=get_args(ChatProtocol), default="openai_responses")
    parser.add_argument("--rates", nargs=4, type=float,
                        metavar=("INPUT", "READ", "WRITE", "OUTPUT"),
                        help="Optional prices per million tokens, all in the same currency.")
    args = parser.parse_args()
    if args.rates and any(not math.isfinite(rate) or rate < 0 for rate in args.rates):
        parser.error("Supply finite, non-negative token rates.")
    if args.revise and args.variant != "generate":
        parser.error("Fixed candidates must be reviewed only once.")
    url = os.environ["LEORNIAN_TEST_DATABASE_URL"]
    settings = Settings(
        database_url=url, model_configuration_mode="development", model_name=args.model,
        model_protocol=args.protocol, delivery_enabled=True, course_context_prewarm=False,
    )
    gateway = ChatCompletionsGateway(settings)
    gateway.require_ready()
    sys.path.insert(0, str(CASES.parents[1] / "tests"))
    with args.report.open("x", encoding="utf-8") as output:
        report = run_study(cases[args.case], args.variant, gateway, output, revise=args.revise,
                           rates=args.rates)
    print(json.dumps(report["usage"]))
    if not report["complete"]:
        return 2
    if args.variant == "defective":
        return int(report["review"] != "target_block")
    return int(report["versions"][-1]["status"] != "ready")


if __name__ == "__main__":
    raise SystemExit(main())
