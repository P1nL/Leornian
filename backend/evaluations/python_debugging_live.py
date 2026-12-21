"""Run the daily or full scripted course, or verify its frozen published history."""

import argparse
import json
import os
from datetime import datetime
from pathlib import Path
from time import monotonic
from typing import get_args
from urllib.parse import urlsplit
from uuid import uuid4

from leornian.agent_runtime.course_prompt import (
    ACTIVITY_PREFIX_LAYOUT,
    ADAPTIVE_TOOLS_LAYOUT,
    CHANNEL_TOOLS_LAYOUT,
    CLAIM_SCOPE_LAYOUT,
    COMPACT_SELECTION_LAYOUT,
    COMPACT_SESSION_LAYOUT,
    COURSE_BASELINE_LAYOUT,
    COURSE_REVIEW_CONTEXT_LAYOUT,
    COURSE_SESSION_LAYOUT,
    DRAFT_FACTS_LAYOUT,
    EVENT_FOCUS_RULE,
    FACT_REVIEW_LAYOUT,
    INLINE_HANDOFF_LAYOUT,
    LITERAL_GUARD_LAYOUT,
    NODE_REFERENCES_LAYOUT,
    PREVIOUS_SESSION_LAYOUT,
    REPLY_ENVELOPE_LAYOUT,
    SESSION_REFERENCES_LAYOUT,
    SHARED_SOURCES_LAYOUT,
    SPLIT_HISTORY_LAYOUT,
    STABLE_REVIEW_LAYOUT,
    VERIFIED_TURN_LAYOUT,
)
from leornian.agent_runtime.gateway import ChatCompletionsGateway
from leornian.agent_runtime.loop import AgentLoop
from leornian.agent_runtime.usage_view import receipt_cost, receipt_tokens
from leornian.bootstrap.services import GoalWorkflow
from leornian.bootstrap.teaching_sessions import TeachingSessionWorkflow
from leornian.bootstrap.tutor import TutorWorkflow
from leornian.modules.learning.contracts import GoalInput
from leornian.modules.tutor.contracts import PlanningInput, TeachingFocus, TurnInput
from leornian.modules.tutor.teaching_session_contracts import (
    FinishTeachingNode,
    OpenTeachingSession,
    PauseTeaching,
    ResumeTeaching,
)
from leornian.platform.config import Settings
from leornian.platform.database import Database
from leornian.platform.model_contracts import ChatProtocol

FIXTURE = Path(__file__).with_name("python_debugging_course.json")
SHORT_FIXTURE = Path(__file__).with_name("python_debugging_short.json")
TRANSFER_FIXTURE = Path(__file__).with_name("python_debugging_transfer.json")
TICKETS_FIXTURE = Path(__file__).with_name("python_debugging_tickets.json")
PRESENTATION = {
    "versions": ["learning_composition.v2"],
    "actions": [
        "learning_practice.v2", "learning_responses.v1", "learning_code_review.v2",
        "learning_programs.v2", "learning_direct_answers.v1", "learning_hints.v1",
        "learning_demo_events.v1", "learning_example_runs.v2", "learning_templates.v1",
    ],
}
EVENT_LAYOUTS = ("append-only-history.v12", "append-only-history.v13", "append-only-history.v14",
                 "append-only-history.v15", "append-only-history.v16", "append-only-history.v17",
                 "append-only-history.v18", "append-only-history.v19", SPLIT_HISTORY_LAYOUT,
                 FACT_REVIEW_LAYOUT, VERIFIED_TURN_LAYOUT, COMPACT_SELECTION_LAYOUT,
                 DRAFT_FACTS_LAYOUT, CLAIM_SCOPE_LAYOUT, LITERAL_GUARD_LAYOUT,
                 SHARED_SOURCES_LAYOUT, INLINE_HANDOFF_LAYOUT, REPLY_ENVELOPE_LAYOUT,
                 COURSE_BASELINE_LAYOUT, COURSE_REVIEW_CONTEXT_LAYOUT, PREVIOUS_SESSION_LAYOUT,
                 COMPACT_SESSION_LAYOUT, SESSION_REFERENCES_LAYOUT, NODE_REFERENCES_LAYOUT,
                 ADAPTIVE_TOOLS_LAYOUT, CHANNEL_TOOLS_LAYOUT, STABLE_REVIEW_LAYOUT,
                 COURSE_SESSION_LAYOUT, ACTIVITY_PREFIX_LAYOUT)
HISTORY_LAYOUTS = ("append-only-history.v9", "append-only-history.v10", "append-only-history.v11",
                   *EVENT_LAYOUTS)
HISTORY_PREFIX = "Course snapshot (data): "
HISTORY_EXCERPT_CHARS = 180


def study_scripts():
    scripts = {}
    for filename in ("cache_courses.json", "cache_plans.json"):
        for case in json.loads(FIXTURE.with_name(filename).read_text(encoding="utf-8")):
            key = case["id"]
            if key in scripts:
                raise ValueError(f"Duplicate study case: {key}")
            lessons = case.get("nodes") or [{"topic": title, "terms": [title], "turns": []}
                                            for title in case["topics"]]
            scripts[key] = {
                "title": case["title"], "domain": case["domain"], "material": case["material"],
                **({"book": case["book"]} if "book" in case else {}),
                "learner_goal": case["goal"] + "请按以下主题各建一个节点，保持顺序",
                "nodes": [{
                    "topic": lesson["topic"], "topic_terms": lesson["terms"],
                    "turns": [{"id": f"{key}_{index}_{number}", "text": text}
                              for number, text in enumerate(lesson["turns"], 1)],
                } for index, lesson in enumerate(lessons, 1)],
            }
    return scripts


def course_script(fixture):
    base = FIXTURE if fixture == TRANSFER_FIXTURE else fixture
    script = json.loads(base.read_text(encoding="utf-8"))
    if fixture == TRANSFER_FIXTURE:
        script["nodes"][-1] = json.loads(fixture.read_text(encoding="utf-8"))
    return script


def calls_for(database, run_id):
    with database.transaction(snapshot=True) as conn:
        rows = conn.execute(
            "SELECT c.id,c.step,c.status,c.http_status,c.usage,c.model_timing,c.dispatched_at, "
            "c.request->>'model' AS model,(c.request->>'max_tokens')::integer AS max_tokens, "
            "c.policy_snapshot->'token_rates' AS token_rates, "
            "(SELECT CASE WHEN count(*)=count(duration_ms) THEN coalesce(sum(duration_ms),0) "
            "END FROM runtime.tool_invocations t "
            "WHERE t.external_call_id=c.id) AS tool_ms, "
            "c.policy_snapshot->>'capability_source' AS capacity_source, "
            "c.policy_snapshot->>'stage' AS stage,c.context_manifest->>'course_phase' AS phase, "
            "c.context_manifest->>'review_tier' AS review_tier, "
            "c.context_manifest->>'fact_review' AS fact_review, "
            "c.context_manifest ? 'lookup_index_conflict' AS lookup_index_conflict, "
            "c.context_manifest->'relation_only_review' AS relation_only_review, "
            "c.policy_snapshot->>'reasoning_effort' AS reasoning_effort, "
            "c.policy_snapshot->>'thinking' AS thinking, "
            "c.policy_snapshot->'course_channel' AS channel, "
            "c.context_manifest->>'item_prompt_layout' AS item_layout, "
            "c.context_manifest->>'course_prompt_layout' AS layout, "
            "c.context_manifest->>'planning_prompt_layout' AS planning_layout, "
            "CASE WHEN c.http_status=200 THEN c.response_body::jsonb#>>'{choices,0,finish_reason}' "
            "END AS finish, "
            "ARRAY(SELECT t.name FROM runtime.tool_invocations t WHERE t.external_call_id=c.id "
            "ORDER BY t.name) AS tools FROM runtime.external_calls c WHERE c.run_id=%s "
            "ORDER BY c.step", (run_id,),
        ).fetchall()
    for row in rows:
        row["tokens"] = receipt_tokens(row.pop("usage"))
        tokens = row["tokens"]
        cost = receipt_cost(row, tokens)
        row.pop("token_rates")
        row["estimated_cost"] = cost.model_dump() if cost else None
        if ({"input", "cached_input"} <= tokens.keys()
                and tokens["cached_input"] <= tokens["input"]):
            tokens["uncached_input"] = tokens["input"] - tokens["cached_input"]
    return rows


def usage(calls):
    sent = [call for call in calls if call["dispatched_at"] is not None]
    tokens = [call["tokens"] for call in sent]
    totals = {key: sum(frame[key] for frame in tokens) if all(key in frame for frame in tokens)
              else None for key in ("input", "cached_input", "uncached_input", "output")}
    estimates = [call.get("estimated_cost") for call in sent]
    costs = None
    if estimates and all(estimates):
        costs = {}
        for estimate in estimates:
            currency = estimate["currency"]
            costs[currency] = costs.get(currency, 0) + estimate["amount"]
    waits = [(call.get("model_timing") or {}).get("duration_seconds") for call in sent]
    return {"calls": len(sent), **totals,
            "not_sent": sum(call.get("status") == "not_sent" for call in calls),
            "unknown": sum(call.get("status") == "unknown" for call in calls),
            "estimated_costs": costs,
            "model_seconds": round(sum(waits), 3) if all(w is not None for w in waits) else None,
            "tool_seconds": sum(call["tool_ms"] for call in sent) / 1000
            if all(call.get("tool_ms") is not None for call in sent) else None,
            "peak_input": max((frame["input"] for frame in tokens), default=None)
            if totals["input"] is not None else None,
            "cache_percent": (round(100 * totals["cached_input"] / totals["input"], 2)
                              if totals["input"] and totals["cached_input"] is not None else None)}


def summarize(runs):
    all_calls = [call for run in runs for call in run["calls"]]
    teaching = [run for run in runs if run["node"] is not None]
    phases = {}
    for call in all_calls:
        phases.setdefault(call["phase"] or call["stage"], []).append(call)
    transitions = []
    continuations = []
    for previous, current in zip(teaching, teaching[1:], strict=False):
        bucket = transitions if current["node"] != previous["node"] else continuations
        bucket.extend(current["calls"])
    repairs = [call for run in teaching for call in run["calls"]
               if call["phase"] in {"author_repair", "re_review", "review_format_repair",
                                    "scope_repair", "handoff_repair", "operation_repair"}]
    return {
        "overall": usage(all_calls),
        "planning": usage([call for run in runs if run["node"] is None for call in run["calls"]]),
        "first_teaching_turn": usage(teaching[0]["calls"] if teaching else []),
        "later_teaching_turns": usage([call for run in teaching[1:] for call in run["calls"]]),
        "node_transitions": usage(transitions),
        "same_node_followups": usage(continuations),
        "teaching_repairs": usage(repairs),
        "resumed_turns": usage([call for run in teaching if run.get("resumed")
                                for call in run["calls"]]),
        "teaching": usage([call for run in teaching for call in run["calls"]]),
        "phases": {phase: usage(calls) for phase, calls in phases.items()},
    }


def select_study_book(database, settings, learner, goal_id, book):
    from leornian.bootstrap.material_intake import MaterialIntakeWorkflow
    from leornian.bootstrap.material_search import MaterialSearchWorkflow
    from leornian.bootstrap.materials import MaterialWorkflow
    from leornian.modules.knowledge.intake_contracts import (
        MaterialDemandInput,
        MaterialTextJobInput,
    )
    from leornian.modules.knowledge.material_contracts import TextMaterialImport
    from leornian.modules.knowledge.retrieval_contracts import MaterialSearchInput
    from leornian.modules.learning.material_contracts import MaterialBindingInput

    intake = MaterialIntakeWorkflow(database, settings)
    materials = MaterialWorkflow(database, settings)
    search = MaterialSearchWorkflow(database, settings)
    demand = intake.create_demand(learner.token, str(uuid4()), MaterialDemandInput(
        goal_id=goal_id, purpose="planning", scope_mode="whole_source", index_mode="lexical",
    ))
    text = "\n\n".join(f"# {part['title']}\n\n{part['text']}" for part in book["chapters"])
    job = intake.submit_text(learner.token, demand.id, str(uuid4()), MaterialTextJobInput(
        expected_demand_revision=demand.revision, material=TextMaterialImport(
            goal_id=goal_id, title=book["title"], source_url="https://book.invalid/cache-study",
            format="markdown", text=text, authorized_use=True, purposes=["planning", "indexing"],
        ),
    ))
    for _ in range(12):
        if job.state not in {"queued", "parsing", "processing", "waiting_dependency"}:
            break
        intake.execute(job.id)
        job = intake.job(learner.token, job.id)
    if job.state != "ready":
        raise ValueError(f"Book preparation stopped: {job.id} {job.state}")
    page = materials.blocks(learner.token, job.document_id, job.document_revision, "planning")
    if page.next_after is not None:
        raise ValueError("The short study book must fit in one page.")
    request = search.submit(learner.token, str(uuid4()), MaterialSearchInput(
        demand_id=demand.id, expected_demand_revision=demand.revision, query=book["title"],
        mode="lexical", document_id=job.document_id, document_revision=job.document_revision,
        required_refs=[block.ref for block in page.blocks],
    ))
    for _ in range(12):
        if request.status not in {"queued", "processing", "waiting_dependency"}:
            break
        search.execute(request.id)
        request = search.get(learner.token, request.id)
    if request.status != "ready":
        raise ValueError(f"Book retrieval stopped: {request.id} {request.status}")
    selection = search.selection(learner.token, request.selection_id)
    binding = materials.bind(learner.token, str(uuid4()), MaterialBindingInput(
        goal_id=goal_id, purpose="planning", expected_binding_revision=0,
        refs=[item.ref for item in selection.evidence],
    ))
    return binding, selection


def check_book_citations(book, route, binding, selection):
    matched = []
    for chapter, node in zip(book["chapters"], route, strict=True):
        cited = [item for item in selection.evidence
                 if item.text.removesuffix("\n") == chapter["text"]
                 and any(citation.binding_id == binding.id
                         and citation.binding_revision == binding.revision
                         and citation.purpose == "planning" and citation.ref == item.ref
                         for citation in node.material_citations)]
        matched.append({"node": node.key, "body_cited": bool(cited),
                        "chapter_matched": any(part.title == chapter["title"]
                                               for part in node.curriculum_chapters)})
    return matched


def run_course(settings, script, report, save):
    database = Database(settings.database_url)
    goals, tutor = GoalWorkflow(database), TutorWorkflow(database, settings)
    sessions = TeachingSessionWorkflow(database)
    gateway = ChatCompletionsGateway(settings)
    gateway.require_ready()
    learner = goals.create_session("Synthetic long-course learner")
    title = script.get("title", "Python 短程序阅读与排错")
    job = goals.submit(learner.token, str(uuid4()), GoalInput(
        title=title, motivation=script["learner_goal"],
    ))
    with database.transaction() as conn:
        event = conn.execute("SELECT event_id FROM platform.outbox WHERE job_id=%s",
                             (job.job_id,)).fetchone()
    goals.process_goal(event["event_id"])
    goal_id = goals.job(learner.token, job.job_id).result_ref
    conversation = tutor.conversation(learner.token, goal_id)
    report["conversation"] = str(conversation.id)
    if "book" in script:
        binding, selection = select_study_book(database, settings, learner, goal_id, script["book"])
        report["book"] = {"selection": str(selection.id), "blocks": len(selection.evidence)}
        save()

    def deliver(accepted, entry, started):
        entry.update(run=str(accepted.run_id), turn=str(accepted.turn_id), calls=[])
        report["runs"].append(entry)
        save()
        handoff = entry["node"] is None and report.get("discussion")
        while True:
            with database.batch() as batch:
                AgentLoop(TutorWorkflow(batch, settings), gateway).run(accepted.run_id)
            run = tutor.get(learner.token, accepted.run_id)
            task = tutor.delivery_task(learner.token, accepted.delivery_task_id)
            entry.update(status=run.status, delivery=task.status, error=run.error_code,
                         reason=task.reason_code, calls=calls_for(database, accepted.run_id))
            save()
            if (handoff and task.status == "waiting_dependency"
                    and run.error_code == "material_pending" and entry["calls"]
                    and entry["calls"][-1]["stage"] == "delivery_review.v1"
                    and all(call["status"] == "result_recorded" for call in entry["calls"])):
                handoff = False
                tutor.resume_delivery(learner.token, accepted.delivery_task_id)
                continue
            if run.status != "queued":
                break
        entry["elapsed_seconds"] = round(monotonic() - started, 2)
        print(entry["id"], run.status, task.status, len(entry["calls"]), flush=True)
        if run.status != "succeeded" or task.status != "accepted":
            report["stopped_at"] = entry["id"]
            return False
        turn = next(item for item in tutor.turn_history(learner.token, conversation.id)
                    if item.id == accepted.turn_id)
        entry["reply"] = turn.assistant_text
        return True

    topics = "；".join(node["topic"] for node in script["nodes"])
    started = monotonic()
    discussion = report.get("discussion", False)
    text = f"{script['learner_goal']}：{topics}。"
    planning = tutor.submit_plan(learner.token, conversation.id, str(uuid4()), PlanningInput(
        text=text + ("没有其他要求，请现在制定学习路线。" if discussion else ""),
        expected_revision=0, response_language="zh", discussion=discussion,
    ))
    if not deliver(planning, {"id": "planning", "node": None}, started):
        return
    plans = goals.snapshot(learner.token).plans
    if len(plans) != 1:
        report["stopped_at"] = "route_not_created"
        return
    plan, = plans
    route = plan.latest.document.nodes
    report["route"] = [{"key": node.key, "title": node.title} for node in route]
    if len(route) != len(script["nodes"]) or not all(
        any(term.casefold() in f"{node.title} {node.objective}".casefold()
            for term in lesson["topic_terms"])
        for node, lesson in zip(route, script["nodes"], strict=True)
    ):
        report["stopped_at"] = "route_topic_mismatch"
        return
    if report.get("scope") == "planning":
        if "book" in script:
            checks = check_book_citations(script["book"], route, binding, selection)
            report["book"]["checks"] = checks
            if not all(item["body_cited"] and item["chapter_matched"] for item in checks):
                report["stopped_at"] = "source_mismatch"
                return
        report["sample_complete"] = True
        return
    tutor.confirm_plan(learner.token, plan.id, plan.latest.revision)
    first = TeachingFocus(kind="node", plan_id=plan.id, expected_plan_revision=plan.latest.revision,
                          node_key=route[0].key)
    session = sessions.command(learner.token, conversation.id, OpenTeachingSession(
        action="open", focus=first, expected_session_revision=0, client_action_id=uuid4(),
    ))
    for node, lesson in zip(route, script["nodes"], strict=True):
        if session.focus.node_key != node.key:
            report["stopped_at"] = f"wrong_node:{node.key}"
            return
        for speech in lesson["turns"]:
            resumed = report.get("resume_after") == len(report["runs"]) - 1
            if resumed:
                paused = sessions.command(learner.token, conversation.id, PauseTeaching(
                    action="pause", expected_session_revision=session.revision,
                    client_action_id=uuid4(),
                ))
                sessions = TeachingSessionWorkflow(database)
                saved = sessions.get(learner.token, conversation.id)
                if not saved.paused or saved.revision != paused.revision:
                    raise ValueError("Pause did not persist.")
                restored = sessions.command(learner.token, conversation.id, ResumeTeaching(
                    action="resume", expected_session_revision=saved.revision,
                    client_action_id=uuid4(),
                ))
                if restored.paused or restored.focus != session.focus:
                    raise ValueError("Resume changed the selected node.")
                session = restored
            started = monotonic()
            accepted = tutor.submit(learner.token, conversation.id, str(uuid4()), TurnInput(
                text=speech["text"], focus=session.focus, node_pacing=True, response_language="zh",
                teaching_session_revision=session.revision, presentation_capabilities=PRESENTATION,
            ))
            entry = {"id": speech["id"], "node": node.key, "question": speech["text"]}
            if resumed:
                entry["resumed"] = True
            if not deliver(accepted, entry, started):
                return
            session = sessions.get(learner.token, conversation.id)
            entry["next_step"] = session.node_window.next_step if session.node_window else None
            if report.get("turn_limit") == len(report["runs"]) - 1:
                report["sample_complete"] = True
                return
        window = session.node_window
        if not window or window.next_step != "wrap_up" or window.after_turn_id != accepted.turn_id:
            report["stopped_at"] = f"finish_not_offered:{node.key}"
            return
        action_id = uuid4()
        session = sessions.command(learner.token, conversation.id, FinishTeachingNode(
            action="finish_node", focus=session.focus, after_turn_id=accepted.turn_id,
            expected_session_revision=session.revision, client_action_id=action_id,
        ))
        ended = goals.snapshot(learner.token).conversations[0].ended_nodes
        if not sessions.receipt(learner.token, conversation.id, action_id) or not any(
            item.node_key == node.key for item in ended
        ):
            report["stopped_at"] = f"finish_not_recorded:{node.key}"
            return
        report["ended_nodes"].append(node.key)
        save()
    report["complete"] = True


def frozen_history(call, published, sources, layout):
    """Verify full published records or an explicitly evidenced compressed prefix."""
    manifest = call["context_manifest"]
    if layout not in HISTORY_LAYOUTS or manifest.get("course_prompt_layout") != layout:
        raise ValueError("unexpected_wire_layout")
    message = call["request"]["messages"][1]
    if message["role"] != "user" or not message["content"].startswith(HISTORY_PREFIX):
        raise ValueError("invalid_history_snapshot")
    snapshot = json.loads(message["content"][len(HISTORY_PREFIX):])
    history = snapshot["history"]
    field = "events" if layout in EVENT_LAYOUTS else "conversation_history"
    entries = history[field]
    if not isinstance(entries, list) or any(not isinstance(item, dict) for item in entries):
        raise ValueError("invalid_history_snapshot")
    records = entries
    if field == "events":
        records = []
        state = dict(snapshot.get("initial_change", {}))
        inherit_focus = layout in (
            SPLIT_HISTORY_LAYOUT, FACT_REVIEW_LAYOUT, VERIFIED_TURN_LAYOUT,
            COMPACT_SELECTION_LAYOUT, DRAFT_FACTS_LAYOUT, CLAIM_SCOPE_LAYOUT, LITERAL_GUARD_LAYOUT,
            SHARED_SOURCES_LAYOUT, INLINE_HANDOFF_LAYOUT, REPLY_ENVELOPE_LAYOUT,
            COURSE_BASELINE_LAYOUT, COURSE_REVIEW_CONTEXT_LAYOUT, PREVIOUS_SESSION_LAYOUT,
            COMPACT_SESSION_LAYOUT, SESSION_REFERENCES_LAYOUT, NODE_REFERENCES_LAYOUT,
            ADAPTIVE_TOOLS_LAYOUT, CHANNEL_TOOLS_LAYOUT, STABLE_REVIEW_LAYOUT,
            COURSE_SESSION_LAYOUT, ACTIVITY_PREFIX_LAYOUT,
        ) and EVENT_FOCUS_RULE in call["request"]["messages"][0]["content"]
        for event_index, entry in enumerate(entries):
            if "change" in entry and isinstance(entry["change"], dict) and (
                entry.keys() == {"change"}
                or layout in {
                    PREVIOUS_SESSION_LAYOUT, COMPACT_SESSION_LAYOUT,
                    SESSION_REFERENCES_LAYOUT, NODE_REFERENCES_LAYOUT, ADAPTIVE_TOOLS_LAYOUT,
                    CHANNEL_TOOLS_LAYOUT, STABLE_REVIEW_LAYOUT, COURSE_SESSION_LAYOUT,
                    ACTIVITY_PREFIX_LAYOUT,
                }
                and entry.keys() == {"change", "update"}
            ):
                for item in entry["change"].get("node.curriculum.nodes") or []:
                    if "competencies_from" not in item:
                        continue
                    source = item["competencies_from"]
                    if source == "confirmed_node":
                        source = event_index
                    elif type(source) is not int or not 0 <= source < event_index:
                        raise ValueError("invalid_competency_reference")
                    confirmed = entries[source].get("change", {}).get("confirmed_node") or {}
                    if (not confirmed.get("competencies")
                            or confirmed.get("key") != item["node_key"]):
                        raise ValueError("competency_reference_differs")
                state.update(entry["change"])
                focus = entry["change"].get("focus") or {}
                if (layout in {NODE_REFERENCES_LAYOUT, ADAPTIVE_TOOLS_LAYOUT, CHANNEL_TOOLS_LAYOUT,
                               STABLE_REVIEW_LAYOUT, COURSE_SESSION_LAYOUT, ACTIVITY_PREFIX_LAYOUT}
                        and focus.get("plan_from") == "curriculum"):
                    curriculum = snapshot["node"]["curriculum"]
                    expanded = {"lesson_id": None, "assessment_receipt_id": None, **focus,
                                "plan_id": curriculum["plan_id"],
                                "expected_plan_revision": curriculum["plan_revision"]}
                    del expanded["plan_from"]
                    state["focus"] = dict(sorted(expanded.items()))
                for key, fields in entry.get("update", {}).items():
                    state[key] = {**state[key], **fields}
            elif (inherit_focus and "focus" not in entry and "turn_id" in entry
                  and isinstance(state.get("focus"), dict)):
                records.append({**entry, "focus": state["focus"]})
            elif entry.get("focus") == state.get("focus"):
                records.append(entry)
            else:
                raise ValueError("history_event_focus_differs")
        if state.get("focus") != manifest.get("focus"):
            raise ValueError("current_event_focus_differs")
    if not isinstance(records, list) or any(not isinstance(item, dict) for item in records):
        raise ValueError("invalid_history_snapshot")
    expected = [turn for turn in published if turn["completed_at"] < call["dispatched_at"]]
    prefix = history.get("compressed_prefix")
    marker = manifest.get("conversation_history_compaction")
    cut, boundary = 0, None
    if prefix is not None or marker is not None:
        if not isinstance(prefix, dict) or not isinstance(marker, dict):
            raise ValueError("invalid_compaction_boundary")
        cut = prefix["turn_count"]
        if type(cut) is not int or not 0 < cut <= len(expected):
            raise ValueError("invalid_compaction_boundary")
        end = expected[cut - 1]
        if (prefix["through_turn_id"] != str(end["id"])
                or marker["through_turn_id"] != str(end["id"])
                or datetime.fromisoformat(marker["completed_at"]) != end["completed_at"]
                or marker["reason"] not in {"pressure", "overflow", "retained"}
                or type(marker["excerpts"]) is not bool):
            raise ValueError("invalid_compaction_boundary")
        excerpts = [
            {"turn_id": str(turn["id"]),
             "learner_excerpt": (turn["user_text"] or "")[:HISTORY_EXCERPT_CHARS],
             "tutor_excerpt": turn["assistant_text"][:HISTORY_EXCERPT_CHARS]}
            for turn in expected[max(0, cut - 2):cut]
        ] if marker["excerpts"] else []
        if prefix["recent_excerpts"] != excerpts:
            raise ValueError("compressed_excerpts_differ")
        boundary = {"reason": marker["reason"], "through_turn_id": str(end["id"]),
                    "turn_count": cut, "excerpts": len(excerpts)}
        if marker["reason"] == "retained":
            binding = manifest.get("learning_memory", {}).get("binding")
            source = next((prior for prior in reversed(sources) if binding is not None
                           and prior["context_manifest"].get("learning_memory", {}).get("binding")
                           == binding
                           and all(prior["context_manifest"]["conversation_history_compaction"][key]
                                   == marker[key] for key in (
                                       "through_turn_id", "completed_at", "excerpts"))
                           and prior["recorded_at"] <= call["dispatched_at"]
                           and (prior["run_id"] == call["run_id"]
                                or prior["dispatched_at"] <= call["run_created_at"])), None)
            if source is None:
                raise ValueError("retained_compaction_source_missing")
            boundary["source_call"] = str(source["id"])
    expected = expected[cut:]
    if [item["turn_id"] for item in records] != [str(turn["id"]) for turn in expected]:
        raise ValueError("published_history_order_or_coverage")
    if any(item.get("learner_text") != turn["user_text"]
           or item.get("tutor_text") != turn["assistant_text"]
           or item.get("focus") != turn["context_focus"]
           or datetime.fromisoformat(item["completed_at"]) != turn["completed_at"]
           for item, turn in zip(records, expected, strict=True)):
        raise ValueError("published_history_content_differs")
    serialized = [json.dumps(item, ensure_ascii=False, separators=(",", ":")) for item in records]
    if f'"{field}":' + json.dumps(entries, ensure_ascii=False, separators=(",", ":")) not in (
        message["content"]
    ):
        raise ValueError("published_history_wire_encoding_differs")
    return {"records": serialized, "turn_ids": [item["turn_id"] for item in records],
            "cut": cut}, boundary


def verify_history(conn, report, expected_layout=None, *, sample_turns=None):
    """Check frozen wire history independently of provider usage and cache receipts."""
    name = report.get("fixture")
    if name == "ticket-position-checks" and report.get("script") == course_script(TICKETS_FIXTURE):
        name = TICKETS_FIXTURE.name
    fixture = next((path for path in (SHORT_FIXTURE, TRANSFER_FIXTURE, TICKETS_FIXTURE)
                    if path.name == name), FIXTURE)
    if name and name.startswith("study:"):
        script = study_scripts()[name.removeprefix("study:")]
        fixture_name = name
    else:
        script = course_script(fixture)
        fixture_name = fixture.name
    speeches = [speech for node in script["nodes"] for speech in node["turns"]]
    teaching = [run for run in report["runs"] if run["node"] is not None]
    published = conn.execute(
        "SELECT id,user_text,assistant_text,context_focus,teaching_intent_id,completed_at "
        "FROM tutor.turns "
        "WHERE conversation_id=%s AND purpose='teaching' AND completed_at IS NOT NULL "
        "AND assistant_text IS NOT NULL AND btrim(assistant_text)<>'' "
        "ORDER BY completed_at,id", (report["conversation"],),
    ).fetchall()
    calls = conn.execute(
        "SELECT c.id,c.run_id,c.request,c.context_manifest,c.dispatched_at,c.status,c.http_status, "
        "c.recorded_at,c.response_body IS NOT NULL AS has_response,"
        "r.input_ref AS turn_id,r.created_at AS run_created_at "
        "FROM runtime.external_calls c JOIN runtime.runs r ON r.id=c.run_id "
        "WHERE r.scope_id=%s AND c.dispatched_at IS NOT NULL "
        "AND (c.context_manifest->>'course_phase' IN ('author','continued_author',"
        "'author_repair','tool_followup','review','re_review','review_format_repair') "
        "OR c.context_manifest ? 'conversation_history_compaction') "
        "ORDER BY c.dispatched_at,c.step,c.id", (report["conversation"],),
    ).fetchall()
    owners = {str(turn["id"]): turn for turn in published}
    by_run = {run["run"]: run for run in teaching}
    roles = {phase: {"checked": 0, "first_empty": None, "append_transitions": 0,
                     "cross_node_transitions": 0, "compaction_transitions": 0}
             for phase in ("author", "review")}
    primary = [call for call in calls if call["context_manifest"].get("course_phase") in roles]
    detected_layout = next((
        call["context_manifest"].get("course_prompt_layout") for call in primary
        if call["context_manifest"].get("course_phase") == "author"
    ), None)
    if expected_layout is None:
        expected_layout = detected_layout
    direct = {str(row["run_id"]) for row in conn.execute(
        "SELECT d.run_id FROM tutor.delivery_tasks d "
        "JOIN runtime.runs r ON r.id=d.run_id "
        "JOIN runtime.external_calls c ON c.id=d.candidate_call_id AND c.run_id=r.id "
        "WHERE r.scope_id=%s AND d.kind='teaching' AND d.status='accepted' "
        "AND d.phase='author' AND d.revision=1 AND c.status='result_recorded' "
        "AND d.candidate_input->'review_routing'='{\"mode\":\"direct\",\"reason\":null}'::jsonb "
        "AND NOT EXISTS (SELECT 1 FROM tutor.delivery_checks k WHERE k.task_id=d.id)",
        (report["conversation"],),
    ).fetchall()}
    expected_calls = {(run["run"], phase) for run in teaching for phase in roles
                      if phase != "review" or run["run"] not in direct}
    actual_calls = {(str(call["run_id"]), call["context_manifest"]["course_phase"])
                    for call in primary}
    previous, seen, errors, boundaries, sources = {}, {}, [], [], []
    checked_calls = 0
    if sample_turns is not None:
        if (not name or not name.startswith("study:") or report.get("scope") != "sample"
                or not report.get("sample_complete") or report.get("complete")
                or not 0 < sample_turns < len(speeches)
                or report.get("turn_limit") != sample_turns or len(teaching) != sample_turns
                or any(run.get("status") != "succeeded" or run.get("delivery") != "accepted"
                       for run in report["runs"])):
            errors.append({"reason": "sample_incomplete"})
    elif (not report.get("complete") or not teaching
          or len(teaching) != report.get("planned_turns")):
        errors.append({"reason": "course_incomplete"})
    if (name != fixture_name
            or report.get("planned_nodes") != len(script["nodes"])
            or report.get("planned_turns") != len(speeches)
            or [(run["id"], run.get("question")) for run in teaching]
            != [(speech["id"], speech["text"]) for speech in speeches[:sample_turns]]):
        errors.append({"reason": "scripted_inputs_differ"})
    if (actual_calls != expected_calls
            or [str(turn["id"]) for turn in published] != [run["turn"] for run in teaching]
            or {str(call["id"]) for call in primary} != {
                call["id"] for run in teaching for call in run["calls"]
                if call["phase"] in roles
            }):
        errors.append({"reason": "course_evidence_coverage"})
    for run in teaching:
        owner = owners.get(run["turn"])
        if (owner is None or owner["user_text"] != run.get("question")
                or owner["assistant_text"] != run.get("reply")
                or owner["teaching_intent_id"] is not None
                or owner["context_focus"].get("node_key") != run["node"]):
            errors.append({"turn": run["id"], "reason": "published_turn_differs"})
    for call in calls:
        phase = call["context_manifest"].get("course_phase")
        run = by_run.get(str(call["run_id"]))
        detail = {"turn": run["id"] if run else str(call["turn_id"]),
                  "phase": phase, "call": str(call["id"])}
        if (call["status"] not in {"result_recorded", "failed_known"}
                or call["recorded_at"] is None or not call["has_response"]):
            errors.append({**detail, "reason": "request_receipt_missing_or_unknown"})
            continue
        if phase in roles and (run is None or str(call["turn_id"]) != run["turn"]
                              or call["context_manifest"].get("focus", {}).get("node_key")
                              != run["node"]
                              or str(call["id"]) not in {
                                  item["id"] for item in run["calls"] if item["phase"] == phase
                              }):
            errors.append({**detail, "reason": "call_binding_differs"})
        try:
            current, boundary = frozen_history(call, published, sources, expected_layout)
        except ValueError as error:
            errors.append({**detail, "reason": str(error)})
            continue
        except (KeyError, IndexError, TypeError):
            errors.append({**detail, "reason": "invalid_history_snapshot"})
            continue
        checked_calls += 1
        for turn_id, record in zip(current["turn_ids"], current["records"], strict=True):
            if seen.setdefault(turn_id, record) != record:
                errors.append({**detail, "record": turn_id,
                               "reason": "published_record_serialization_changed"})
        if boundary:
            boundaries.append({**detail, **boundary})
            if call["status"] == "result_recorded" and call["http_status"] == 200:
                sources.append(call)
        if phase not in roles or run is None:
            continue
        totals, prior = roles[phase], previous.get(phase)
        if prior is None:
            totals["first_empty"] = not current["records"] and current["cut"] == 0
            if not totals["first_empty"] and run == teaching[0]:
                errors.append({**detail, "reason": "first_history_is_not_empty"})
        else:
            removed = current["cut"] - prior["cut"]
            retained = prior["records"][max(0, removed):]
            if removed < 0 or current["records"][:len(retained)] != retained:
                errors.append({**detail, "reason": "history_changed_or_reordered"})
            else:
                totals["append_transitions"] += 1
                totals["cross_node_transitions"] += int(prior["node"] != run["node"])
                totals["compaction_transitions"] += int(removed > 0)
        previous[phase] = {**current, "node": run["node"]}
        totals["checked"] += 1
    return {
        "status": "failed" if errors else "passed",
        "direct_turns": len(direct),
        "scope": "sample" if sample_turns is not None else "course",
        "expected_layout": expected_layout, "detected_layout": detected_layout,
        "scripted_turns": len(speeches), "checked_calls": checked_calls,
        "turns": len(teaching), "published": len(published),
        "roles": roles, "boundaries": boundaries, "errors": errors,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--verify-history", type=Path, metavar="REPORT")
    variant = parser.add_mutually_exclusive_group()
    variant.add_argument("--short", action="store_const", dest="fixture", const=SHORT_FIXTURE,
                         help="Run the daily 3-node, 10-turn course instead of the full course.")
    variant.add_argument("--transfer", action="store_const", dest="fixture", const=TRANSFER_FIXTURE,
                         help="Use an independent reverse-traversal task for the final lesson.")
    variant.add_argument("--tickets", action="store_const", dest="fixture", const=TICKETS_FIXTURE,
                         help="Run the independent 3-node, 6-turn ticket course.")
    variant.add_argument("--study", help="Run one named cache study case on the Responses channel.")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--plan-only", action="store_true", help="Stop before route confirmation.")
    scope.add_argument("--turn-limit", type=int, help="Sample a strict prefix of teaching turns.")
    parser.add_argument("--resume-after", type=int, help="Pause and reopen after a teaching turn.")
    parser.add_argument("--discussion", action="store_true",
                        help="Start with a reviewed discussion request before route generation.")
    channel = parser.add_mutually_exclusive_group()
    channel.add_argument("--responses", action="store_true", help="Use the Responses channel.")
    channel.add_argument("--protocol", choices=get_args(ChatProtocol))
    parser.add_argument("--expected-layout", choices=HISTORY_LAYOUTS)
    parser.add_argument("--model")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if args.expected_layout and not args.verify_history:
        parser.error("--expected-layout requires --verify-history.")
    if not args.live and (
        args.fixture or args.discussion or args.responses or args.study or args.protocol
    ):
        parser.error("Course options require --live; verification uses the report's fixture.")
    if args.plan_only and not args.study or (
        args.turn_limit is not None and not (args.study or args.verify_history)
    ):
        parser.error("Sampling requires --study.")
    url = os.environ["LEORNIAN_TEST_DATABASE_URL"]
    target = urlsplit(url)
    if target.hostname not in {"localhost", "127.0.0.1"} or target.path != "/leornian_test":
        parser.error("Only local leornian_test is accepted.")
    if args.verify_history:
        report = json.loads(args.verify_history.read_text(encoding="utf-8"))
        if args.resume_after is not None and report.get("resume_after") != args.resume_after:
            parser.error("The selected report used a different resume boundary.")
        with Database(url).transaction(snapshot=True) as conn:
            result = verify_history(
                conn, report, args.expected_layout, sample_turns=args.turn_limit,
            )
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result["status"] == "passed" else 2
    if not args.model or not args.report:
        parser.error("--live requires --model and --report.")
    fixture = args.fixture or FIXTURE
    if args.study:
        script = study_scripts().get(args.study)
        if not script:
            parser.error("Unknown study case.")
        turns = sum(len(node["turns"]) for node in script["nodes"])
        if args.turn_limit is not None and not 0 < args.turn_limit < turns:
            parser.error("Use a positive limit smaller than the scripted course.")
        args.discussion = args.responses = True
    else:
        script = course_script(fixture)
    if args.resume_after is not None:
        count = args.turn_limit or sum(len(node["turns"]) for node in script["nodes"])
        if args.plan_only or not 0 < args.resume_after < count:
            parser.error("Resume requires at least one teaching turn before and after the pause.")
    settings = Settings(database_url=url, model_name=args.model,
                        model_configuration_mode="development", delivery_enabled=True,
                        model_protocol=args.protocol or (
                            "openai_responses" if args.responses else "chat_completions"
                        ),
                        course_adaptive_routing=True, course_context_prewarm=False)
    report = {"model": args.model, "protocol": settings.model_protocol,
              "discussion": args.discussion, "fixture": fixture.name,
              "planned_nodes": len(script["nodes"]),
              "planned_turns": sum(len(node["turns"]) for node in script["nodes"]),
              "adaptive_routing": True, "prewarm": False, "runs": [], "ended_nodes": [],
              "complete": False}
    if args.resume_after is not None:
        report["resume_after"] = args.resume_after
    if args.study:
        if settings.model_thinking != "enabled" or settings.model_stage_thinking.strip() != "{}":
            parser.error("Study requires thinking enabled without stage overrides.")
        report.update(fixture=f"study:{args.study}", domain=script["domain"],
                      material=script["material"], turn_limit=args.turn_limit,
                      scope="planning" if args.plan_only or not turns else
                      "sample" if args.turn_limit else "course")
    with args.report.open("x", encoding="utf-8") as output:
        started = monotonic()

        def save():
            report["elapsed_seconds"] = round(monotonic() - started, 2)
            report["summary"] = summarize(report["runs"])
            output.seek(0)
            json.dump(report, output, ensure_ascii=False, indent=2, default=str)
            output.truncate()
            output.flush()

        print("REPORT", args.report, flush=True)
        try:
            run_course(settings, script, report, save)
        finally:
            save()
    return 0 if report["complete"] or report.get("sample_complete") else 2


if __name__ == "__main__":
    raise SystemExit(main())
