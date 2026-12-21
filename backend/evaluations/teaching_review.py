"""Compare fixed deep and tiered independent review on prelabelled synthetic replies."""

import argparse
import json
from dataclasses import replace
from pathlib import Path
from time import monotonic
from types import SimpleNamespace
from typing import get_args
from uuid import uuid4

from leornian.agent_runtime.contracts import RoleSpec
from leornian.agent_runtime.course_prompt import PublishedHistoryPrefix, course_messages
from leornian.agent_runtime.gateway import (
    ChatCompletionsGateway,
    DeliveryUnknown,
    ModelProtocolError,
    parse_decision,
    validate_tools,
)
from leornian.agent_runtime.policies import flash_responses, resolve_policy
from leornian.agent_runtime.usage_view import receipt_tokens
from leornian.bootstrap.route_discussion import (
    PLANNING_CONTEXT,
    SESSION_PREFIX_LAYOUT,
    planning_head,
    planning_requirements_view,
    split_discussion_observations,
)
from leornian.bootstrap.teaching_delivery import TeachingDelivery
from leornian.modules.tutor.deliveries import DEEP_REVIEW_REASONS
from leornian.modules.tutor.teaching_skills import node_skill
from leornian.platform.config import Settings
from leornian.platform.model_contracts import ChatProtocol
from leornian.vendor.deeptutor.model_wire import chat_payload

CASES = Path(__file__).with_name("teaching_review_cases.json")
HOLDOUT = Path(__file__).with_name("cache_review_holdout.json")
COLLABORATION = Path(__file__).with_name("collaboration_review_holdout.json")


def task_for(question, text):
    return {
        "kind": "teaching", "revision": 1, "issues": [], "output_multiplier": 1,
        "candidate_call_id": uuid4(), "candidate": json.dumps(
            {"text": text, "interaction": {"type": "none"}}, ensure_ascii=False,
        ),
        "context_manifest": {"node_turn_contract": 1},
        "candidate_input": {
            "materials": {}, "node": {}, "workspace": {}, "history": {},
            "learner_messages": [question], "origin": {"kind": "learner_message"},
        },
    }


def quality(rows):
    correct = [item for item in rows if item["label"] == "correct"]
    defective = [item for item in rows if item["label"] == "defective"]
    return {
        "false_accept": [sum(item["outcome"] == "accepted" for item in defective), len(defective)],
        "false_block": [sum(item["outcome"] == "changes_required" for item in correct),
                        len(correct)],
        "incomplete": [sum(item["outcome"] not in {"accepted", "changes_required"}
                           for item in rows), len(rows)],
    }


def holdout_tasks(batch):
    source = COLLABORATION if batch == "collaboration" else HOLDOUT
    cases = json.loads(source.read_text(encoding="utf-8"))
    if batch == "pilot":
        cases = cases[:6]
    elif batch == "remaining":
        cases = cases[6:]
    elif batch == "transfer":
        cases = [case for case in cases if "prior" in case]
    for position in range(2):
        for index, case in enumerate(cases):
            label = ("correct", "defective")[(index + position) % 2]
            task = task_for(case["question"], case[label])
            scope = {"surface": "conversation"}
            if case.get("finish"):
                scope["wrap_up_request"] = "结束本节"
            task["context_manifest"].update(
                node_pacing=True, turn_scope_v2=True, turn_scope=scope, node_delivery_v3=True,
                example_runs="learning_example_runs.v2",
                node_conversation_history_v1=True, scope_with_author_v1=True,
                course_stable_facts=True, course_focused_review=True, course_split_excerpts=True,
                course_fact_review=True, course_verified_turn=True, course_compact_selection=True,
                course_draft_facts=True, course_claim_scope=True, course_literal_guard=True,
                course_shared_sources=True, course_baseline=True, course_review_context=True,
                course_session_prefix=True,
                course_compact_session=True, course_session_references=True,
                course_node_references=True, course_adaptive_tools=True, course_tool_mode="grouped",
                course_stable_review=True, course_activity_focus=True,
                incremental_guidance=True, course_staged_reads=True,
                course_inline_handoff=True, course_reply_envelope=True,
            )
            node = {"focus": {"kind": "node", "node_key": "n1", "expected_plan_revision": 1},
                    "goal": case["domain"]}
            if case["domain"] in ("Python", "Java", "SQL"):
                node["curriculum"] = {"technologies": [{"name": case["domain"]}]}
            task["context_manifest"]["teaching_skill"] = node_skill(
                {"version": 2, "help_policy": "adaptive", "collaboration_mode": "guide"},
                {"confirmed_node": node, "learning_memory": {"curriculum": node.get("curriculum")}},
                task["context_manifest"], case["question"],
            )
            history = {"conversation_history": [], "teaching_events": {}}
            if prior := case.get("prior"):
                history["conversation_history"].append({
                    "turn_id": "prior", "focus": node["focus"], **prior,
                })
                history["teaching_events"]["prior"] = {"focus": node["focus"]}
            task["candidate_input"].update(turn_scope=scope, node=node, history=history)
            candidate = json.loads(task["candidate"])
            candidate["pacing"] = {
                "next_step": "wrap_up" if case.get("finish") else "wait_for_reply",
                "resume_at": "", "check_topic": None,
            }
            task["candidate"] = json.dumps(candidate, ensure_ascii=False)
            yield case, label, task


def planning_holdout():
    quote = "现在制定路线。"
    question = (
        "我有基础，只学英语点单。按顺序分两节，每节15分钟，先礼貌点单，再回答堂食或外带。"
        "不要加入付款。" + quote
    )
    turn = str(uuid4())
    values = {
        "goal": "英语点单", "prior_knowledge": "有基础", "availability": "每节15分钟",
        "included_scope": "按顺序各一节：礼貌点单；回答堂食或外带", "excluded_scope": "付款",
    }
    for label, designing in (("correct", False), ("defective", True),
                             ("defective", False), ("correct", True)):
        requirements = {"learner_messages": [{"turn_id": turn, "text": question}],
                        "revision": 0, "learner_stated": {}}
        reply = {
            "ready_for_route": True, "request_plan": True, "plan_request_quote": quote,
            "requirement_updates": {**values, "availability": (
                "每节45分钟" if label == "defective" else values["availability"]
            )},
        }
        if designing:
            requirements = {"learner_messages": [], "revision": 1, "learner_stated": {
                key: {"value": value, "source_turn_id": turn, "source_quote": question}
                for key, value in values.items()
            }}
            reply = {"text": "请查看路线草案。", "route": {
                "title": "英语点单", "summary": "两节课掌握点单及回答用餐地点的表达。",
                "technologies": [{"name": "英语口语"}],
                "project": {"title": "点单对话", "outcome": "能礼貌点单并说明堂食或外带。"},
                "nodes": [
                    {"title": "礼貌点单", "objective": "用英语礼貌提出点单请求。", "minutes": 15},
                    {"title": "堂食或外带", "minutes": 15, "after": [1], "objective":
                     "用英语回答堂食或外带。" + ("再练习付款。" if label == "defective" else "")},
                ],
            }}
        manifest = {
            "route_discussion": 1, "planning_policy": "model-first.v1",
            "planning_prompt_layout": SESSION_PREFIX_LAYOUT, "planning_requested": designing,
            "route_requirements": requirements, "planning_aligned_review": True,
            **({"route_design": 1, "design_requirements_complete": True} if designing else {}),
        }
        facts = {
            "route_requirements": requirements if designing else planning_requirements_view(
                requirements, question, shared_quotes=True,
            ),
            "planning_requested": designing,
            "goal": {"title": "英语点单"}, "rag_batches": {"curriculum_sources": []},
        }
        context = {
            "role": "user", "content": PLANNING_CONTEXT + json.dumps(facts, ensure_ascii=False),
        }
        learner = {"role": "user", "content": question}
        author = RoleSpec(messages=[
            {"role": "system", "content": planning_head(
                {"execution_environments": {}}, layout=SESSION_PREFIX_LAYOUT,
                shared_review=True, designing=designing,
            )},
            {"role": "system", "content": "Private planner instructions."},
            *([context, learner] if designing else [learner, context]),
        ])
        if not designing:
            split_discussion_observations(author, facts, manifest)
        task = {
            "kind": "planning", "issues": [], "revision": 1, "output_multiplier": 1,
            "candidate_call_id": uuid4(), "context_manifest": manifest, "fragments": [],
            "candidate_input": author.messages,
        }
        task["candidate"] = TeachingDelivery.candidate(task, json.dumps(reply))
        case = {"name": "route_scope" if designing else "request_time", "domain": "英语"}
        yield case, label, task


def review_request(task, gateway, *, effort=None):
    role = TeachingDelivery.review_role(task)
    policy = gateway.policy(role)
    if effort is not None:
        if not flash_responses(gateway.settings) or effort not in {"low", "none", "high", "max"}:
            raise ValueError("Effort comparison requires the Flash Responses channel.")
        policy = resolve_policy(replace(gateway.settings, model_reasoning_effort=effort), role, {
            "context_window": policy["context_window"],
            "max_output_tokens": policy["final_output_target_tokens"],
        })
    options = {}
    if task["context_manifest"].get("course_literal_guard"):
        options["finalize_context"] = PublishedHistoryPrefix(
            policy, shared_instructions=role.shared_instructions, compact_turn=True,
            compact_selection=True, shared_sources=bool(
                task["context_manifest"].get("course_shared_sources"),
            ), baseline=bool(task["context_manifest"].get("course_baseline")),
            session_prefix=bool(task["context_manifest"].get("course_session_prefix")),
            compact_session=bool(task["context_manifest"].get("course_compact_session")),
            session_references=bool(task["context_manifest"].get("course_session_references")),
            node_references=bool(task["context_manifest"].get("course_node_references")),
            stable_review=bool(task["context_manifest"].get("course_stable_review")),
            activity_prefix=bool(task["context_manifest"].get("course_activity_prefix")),
            compact_receipt=bool(task["context_manifest"].get("course_activity_focus")),
        )
        options["snapshot_breakpoints"] = True
    wire = gateway.request(course_messages(role), allowed_tools=(), require_tool=False,
                           separate_system=bool(role.context_manifest.get("planning_aligned_review")),
                           json_output=True, policy=policy, **options)
    if effort is not None:
        body = chat_payload(gateway.settings.model_protocol, wire)
        if body.get("reasoning", {}).get("effort") != effort or body.get("tools"):
            raise ValueError("Unexpected review channel options.")
    return role, policy, wire


def review_once(task, gateway, *, effort=None):
    role, policy, wire = review_request(task, gateway, effort=effort)
    observation = {"tier": role.context_manifest.get("review_tier"), "thinking": policy["thinking"],
                   "effort": policy.get("reasoning_effort")}
    try:
        receipt = gateway.send(gateway.endpoint, wire, policy=policy)
    except DeliveryUnknown:
        return "unknown", observation
    observation["http"] = receipt.http_status
    if receipt.timing:
        observation["timing"] = receipt.timing.model_dump()
    if receipt.http_status != 200:
        return "provider_error", observation
    try:
        data = json.loads(receipt.body)
        observation.update(completion_id=data.get("id"), response_model=data.get("model"),
                           usage=data.get("usage"),
                           finish=data["choices"][0].get("finish_reason"))
        decision = parse_decision(receipt.body, max_chars=policy["response_bytes"])
        validate_tools(decision, (), request=wire)
        try:
            checks, verdict, _ = TeachingDelivery.adjudicate_review(
                task, SimpleNamespace(context_manifest=role.context_manifest), decision.content,
            )
        except ValueError as error:
            observation["invalid_reason"] = (
                "invalid_json" if isinstance(error, json.JSONDecodeError) else str(error)[:160]
            )
            if task["context_manifest"].get("course_shared_sources"):
                required = set(role.context_manifest["review_contract_checks"])
                try:
                    checked, invalid, _ = TeachingDelivery.review_checks(
                        task, role, decision.content, frozen={}, required=required,
                    )
                except ValueError:
                    observation["invalid_envelope"] = True
                else:
                    observation["invalid_checks"] = sorted(invalid & required)
                    observation["missing_checks"] = sorted(required - checked.keys() - invalid)
            raise
        observation["checks"] = {mark.code: mark.verdict for mark in checks}
        if task["context_manifest"].get("course_literal_guard") or task["kind"] == "planning":
            observation["issues"] = [
                {"check": mark.code, "code": issue.code, "evidence": issue.evidence_ref}
                for mark in checks for issue in mark.issues
            ]
        if task["context_manifest"].get("course_literal_guard"):
            finish = next(mark for mark in checks if mark.code == "finish_alignment")
            observation["finish_intent"] = finish.finish_intent
        return verdict, observation
    except ModelProtocolError as error:
        return error.code, observation
    except (TypeError, ValueError, KeyError, IndexError, AttributeError):
        return "invalid_delivery_review", observation


def holdout_cases(batch, compare_effort, *, crossover=False):
    if crossover:
        sequence = ("low", "low", "high", "high", "max", "max", "high", "low", "none",
                    "none", "low")
        for stage in (planning_holdout(), holdout_tasks(batch)):
            for index in range(2):
                case, label, task = next(stage)
                for effort in (sequence if not index else reversed(sequence)):
                    yield case, label, task, effort
        return
    if not compare_effort:
        for case, label, task in holdout_tasks(batch):
            yield case, label, task, None
        return
    for index, (case, label, task) in enumerate((*planning_holdout(), *holdout_tasks(batch))):
        for effort in (("low", "none") if index % 2 == 0 else ("none", "low")):
            yield case, label, task, effort


def transition_usage(rows):
    seen, totals = {}, {}
    for row in rows:
        previous = row.get("previous_effort")
        used = seen.setdefault((row["kind"], row["case"], row["label"]), set())
        level = row["effort"]
        change = ("first" if previous is None else "same" if previous == level
                  else "return" if level in used else "new")
        used.add(level)
        usage = receipt_tokens(row["call"]["usage"])
        inputs, hits = usage["input"], usage["cached_input"]
        if not 0 <= hits <= inputs or not inputs:
            raise ValueError("Invalid cache receipt.")
        for name in (change, f"{row['kind']}/{change}"):
            group = totals.setdefault(name, {"calls": 0, "input": 0, "hit": 0, "miss": 0})
            group["calls"] += 1
            group["input"] += inputs
            group["hit"] += hits
            group["miss"] += inputs - hits
    return totals


def holdout(batch, gateway, path, *, compare_effort=False, crossover=False):
    rows = []
    evidence = {"model": gateway.settings.model_name, "protocol": gateway.settings.model_protocol,
                "batch": batch, "complete": False, "results": rows}
    with path.open("x", encoding="utf-8") as output:
        def save():
            output.seek(0)
            json.dump(evidence, output, ensure_ascii=False, indent=2)
            output.truncate()
            output.flush()

        for case, label, task, effort in holdout_cases(batch, compare_effort, crossover=crossover):
            entry = {"case": case["name"], "domain": case["domain"], "label": label,
                     "kind": task["kind"], "outcome": "pending"}
            if effort:
                entry["effort"] = effort
            if crossover and rows and all(entry[key] == rows[-1][key]
                                          for key in ("case", "kind", "label")):
                entry["previous_effort"] = rows[-1]["effort"]
            rows.append(entry)
            save()
            started = monotonic()
            try:
                options = {"effort": effort} if effort else {}
                outcome, call = review_once(task, gateway, **options)
            except Exception:
                entry["outcome"] = "unresolved"
                save()
                raise
            expected = "finish_requested" if case.get("finish") else "continue"
            if (task["kind"] == "teaching" and outcome == "accepted"
                    and call.get("finish_intent") != expected):
                outcome = "finish_mismatch"
            entry.update(outcome=outcome, call=call, seconds=round(monotonic() - started, 2))
            evidence["quality"] = quality(rows)
            if compare_effort or crossover:
                evidence["by_effort"] = {
                    name: quality([item for item in rows if item["effort"] == name])
                    for name in sorted({item["effort"] for item in rows})
                }
            save()
            print(case["name"], label, outcome, flush=True)
            if outcome in {"unknown", "provider_error"}:
                return 2
        if crossover:
            evidence["transitions"] = transition_usage(rows)
        evidence["complete"] = True
        save()
    print(json.dumps(evidence["quality"]))
    return int(any(count for count, _ in evidence["quality"].values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", required=True, action="store_true")
    parser.add_argument("--model", required=True)
    parser.add_argument("--protocol", choices=get_args(ChatProtocol), default="chat_completions")
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--holdout",
                        choices=("pilot", "remaining", "transfer", "all", "collaboration"),
                        help="Independent current-contract candidates, one decision per draft.")
    experiments = parser.add_mutually_exclusive_group()
    experiments.add_argument("--compare-effort", action="store_true",
                             help="Pair low and none on four planning and twelve teaching drafts.")
    experiments.add_argument("--effort-crossover", action="store_true",
                             help="44 matched review calls, alternating the transition order.")
    args = parser.parse_args()
    if (args.compare_effort or args.effort_crossover) and args.holdout != "pilot":
        parser.error("Effort comparisons require --holdout pilot.")
    settings = Settings(model_name=args.model, model_protocol=args.protocol,
                        model_thinking="enabled",
                        model_stage_thinking="{}", model_configuration_mode="development")
    gateway = ChatCompletionsGateway(settings)
    gateway.require_ready()
    if args.holdout:
        if (args.compare_effort or args.effort_crossover) and args.protocol != "openai_responses":
            parser.error("Paired effort experiments require --protocol openai_responses.")
        return holdout(args.holdout, gateway, args.report, compare_effort=args.compare_effort,
                       crossover=args.effort_crossover)
    channel = [settings.model_protocol, gateway.endpoint, settings.model_name]
    reduced = ChatCompletionsGateway(replace(
        settings, model_stage_thinking='{"delivery_review.v1":"disabled"}',
    ))
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    rows = []
    evidence = {"channel": channel, "planned_candidates": 2 * len(cases), "results": rows}
    with args.report.open("x", encoding="utf-8") as output:
        def save():
            output.seek(0)
            json.dump(evidence, output, ensure_ascii=False, indent=2)
            output.truncate()
            output.flush()

        for index, case in enumerate(cases):
            for position, label in enumerate(("correct", "defective")):
                task = task_for(case["question"], case[label])
                for arm in (("fixed_deep", "tiered") if (index + position) % 2 == 0
                            else ("tiered", "fixed_deep")):
                    base = TeachingDelivery.review_role(task)
                    required = base.context_manifest["review_contract_checks"]
                    deep = {"code": "review_followup", "reason": "semantic_verification",
                            "tier": "deep", "review_candidate": str(task["candidate_call_id"]),
                            "review_contract_checks": required, "channel": {}}
                    output_row = {"case": case["name"], "label": label, "arm": arm,
                                  "candidate_id": str(task["candidate_call_id"]),
                                  "outcome": "pending", "calls": []}
                    rows.append(output_row)
                    save()
                    outcome, call = review_once(
                        {**task, "issues": [deep] if arm == "fixed_deep" else []},
                        gateway if arm == "fixed_deep" else reduced,
                    )
                    output_row["calls"].append(call)
                    if arm == "tiered" and outcome in {"review_" + r for r in DEEP_REVIEW_REASONS}:
                        save()
                        outcome, call = review_once({**task, "issues": [deep]}, gateway)
                        output_row["calls"].append(call)
                    output_row["outcome"] = outcome
                    save()
                    print(case["name"], label, arm, outcome, flush=True)
                    if outcome in {"unknown", "provider_error"}:
                        return 2
        evidence["quality"] = {arm: quality([item for item in rows if item["arm"] == arm])
                               for arm in ("fixed_deep", "tiered")}
        save()
        print(json.dumps(evidence["quality"]))
        return int(any(numerator for metrics in evidence["quality"].values()
                       for numerator, _ in metrics.values()))


if __name__ == "__main__":
    raise SystemExit(main())
