import json
from collections import Counter
from io import StringIO
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest
from test_dt_model_protocols import responses_result, responses_user_texts, sse_response
from test_item_supply import finish, request_data, review
from test_item_supply import supply_setup as supply_setup

from evaluations.cache_prefix import course_rows, generation_rows, study_results, summarize
from evaluations.generation_study import (
    estimated_cost,
    fixed_pack,
    fixed_submission,
    generation_cases,
    pack_request,
    run_study,
)
from evaluations.learning_path import LearningPath
from evaluations.python_debugging_live import check_book_citations, select_study_book, study_scripts
from evaluations.teaching_review import (
    holdout,
    holdout_cases,
    holdout_tasks,
    planning_holdout,
    review_request,
    transition_usage,
)
from leornian.agent_runtime.gateway import ChatCompletionsGateway
from leornian.bootstrap.teaching_delivery import (
    TeachingDelivery,
    bind_revision_checkpoint,
    revision_checkpoint,
)
from leornian.modules.item_bank.supply import Packs
from leornian.modules.item_bank.supply_contracts import REVIEW_ROLES, SLOTS
from leornian.platform.config import Settings
from leornian.vendor.deeptutor.model_wire import chat_payload


def sample(number, course, text, hit, *, turn=1):
    return {
        "id": number, "course": course, "turn": turn, "phase": "author", "material": "none",
        "section": "teaching", "endpoint": "local", "http_status": 200,
        "status": "result_recorded", "dispatched_at": 2 * number, "recorded_at": 2 * number + 1,
        "request": {"_wire_protocol": "openai_responses.v1", "model": "model",
                    "stream": True, "max_tokens": 64,
                    "messages": [{"role": "system", "content": "abc"},
                                 {"role": "user", "content": text}]},
        "usage": {"input_tokens": len(text) + 3, "input_tokens_details": {"cached_tokens": hit},
                  "output_tokens": 10},
    }


def test_prefix_uses_one_prior_request_and_splits_first_reads_from_matched_reads():
    rows = [sample(1, "alpha", "hello", 7), sample(2, "beta", "help", 4),
            sample(3, "alpha", "hello!", 9, turn=2)]
    result = summarize(rows, list)
    first, cross, last = result["calls"]
    assert first["prefix"] == 0 and first["utilization_pct"] is None
    assert cross["origin"] == "cross" and cross["prefix"] == 6
    assert last["origin"] == "within" and last["same"] == 8 and last["cross"] == 6
    totals = result["groups"]["teaching"]
    assert totals["hit_pct"] == round(100 * 20 / 24, 2)
    assert totals["utilization_pct"] == round(100 * 13 / 14, 2)
    assert totals["covered_pct"] == round(100 * 12 / 14, 2)
    assert totals["gap"] == 2 and totals["over"] == 8
    assert result["groups"]["teaching/turn_first"]["no_prefix_hit"] == 7
    assert result["groups"]["teaching/turn_later"]["miss"] == 0


def test_equal_tools_are_comparable_but_a_changed_tool_breaks_the_prefix():
    rows = [sample(index, "one", "evidence", 0) for index in range(3)]
    for row, name in zip(rows, ["read", "read", "search"], strict=True):
        row["request"]["tools"] = [{"type": "function", "function": {"name": name}}]
    first, second, third = summarize(rows, list)["calls"]
    assert second["prefix"] == first["visible"] > len("abcevidence")
    assert third["prefix"] == 0 and third["repeated"] > 0


@pytest.mark.parametrize("protocol", ["anthropic", "azure_openai", "chat_completions", "dashscope"])
def test_prefix_projects_the_selected_protocol_and_counts_cache_writes_once(protocol):
    rows = [sample(index, "one", "evidence", 4) for index in range(2)]
    for row in rows:
        request = row["request"]
        if protocol in {"chat_completions", "dashscope"}:
            del request["_wire_protocol"]
        else:
            request["_wire_protocol"] = protocol + ".v1"
        if protocol in {"anthropic", "dashscope"}:
            request["_cache_points"] = [0]
    first, second = summarize(rows, list)["calls"]
    assert first["visible"] == second["prefix"] == len("abcevidence")
    call = {"tokens": {"input": 110, "cached_input": 80, "cache_write": 10, "output": 5}}
    assert estimated_cost([call], [1, 0.1, 1.25, 4]) == (20 + 8 + 12.5 + 20) / 1_000_000
    del call["tokens"]["cache_write"]
    assert estimated_cost([call], [1, 0.1, 1.25, 4]) is None


def test_repeating_a_course_is_not_a_new_script_or_an_independent_cross_topic_match():
    rows = [sample(1, "one", "abc", 0), sample(2, "two", "abc", 4)]
    reports = []
    for row in rows:
        row["fixture"] = "same"
        reports.append({
            "scope": "sample", "fixture": "same", "sample_complete": True,
            "runs": [{"node": "n1", "delivery": "accepted", "status": "succeeded",
                      "elapsed_seconds": 4}],
        })
    groups = summarize(rows, list)["groups"]
    assert groups["teaching/best_repeat"]["cross"] == 0
    study = study_results(reports, groups)
    assert study["distinct_scripts"] == 1 and study["sessions"] == 2
    assert study["completed_courses"] == 0 and study["published_turns"] == 2
    assert study["per_published_turn"] == {"calls": 1, "miss": 4, "output": 10, "seconds": 4}
    with pytest.raises(ValueError, match="Do not pool"):
        course_rows(None, [*reports, {"scope": "course"}])


def test_linked_material_check_is_counted_once_with_its_planning_run():
    calls = [
        {**sample(1, "one", "abc", 0), "owner": "run", "run_id": "run", "scope_id": "one",
         "phase": None, "stage": "planner.v1", "planning_layout": "v18"},
        {**sample(2, "one", "xyz", 2), "owner": "run", "run_id": "check", "scope_id": "one",
         "phase": None, "stage": "material_check.v1", "planning_layout": None},
    ]
    conn = SimpleNamespace(execute=lambda *_: SimpleNamespace(fetchall=lambda: calls))
    report = {"conversation": "one", "runs": [
        {"run": "run", "node": None, "calls": [{"id": "1", "dispatched_at": 2}]},
    ]}
    groups = summarize(course_rows(conn, [report]), list)["groups"]
    assert groups["planning"]["calls"] == 2
    assert groups["planning/material_check.v1"]["miss"] == 4


def test_pack_study_includes_blind_and_six_reviews_without_counting_teaching(
    database, session, supply_setup,
):
    supply, _, _, plan, _ = supply_setup
    pack = supply.submit(session.token, plan.id, str(uuid4()), request_data())
    finish(database, supply_setup, pack)
    with database.transaction(snapshot=True) as conn:
        rows = generation_rows(conn, [pack.pack_id])
    assert len(rows) == 8
    for row in rows:
        row["usage"]["prompt_cache_hit_tokens"] = 64 if row["phase"] == "item_review.v1" else 0
    groups = summarize(rows, str.split)["groups"]
    assert groups["generation"]["hit_pct"] == 60
    assert groups["generation/item_author.v1"]["calls"] == 1
    assert groups["generation/item_blind.v1"]["calls"] == 1
    assert groups["generation/item_review.v1"]["calls"] == 6
    assert groups["generation/review/technical"]["miss"] == 16
    assert "teaching" not in groups


def test_generation_batches_cover_the_teaching_courses_and_isolate_single_defects():
    cases = generation_cases()
    assert set(cases) == {
        name for name, course in study_scripts().items() if course["nodes"][0]["turns"]
    }
    formats = set()
    for batch in ("pilot", "remaining"):
        selected = [case for case in cases.values() if case["batch"] == batch]
        assert len({case["domain"] for case in selected}) == len(selected) == 6
        assert {case["defect"]["role"] for case in selected} == set(REVIEW_ROLES)
        for case in selected:
            request = pack_request(case).model_dump(mode="json")
            assert set(case["items"]) == set(SLOTS)
            source_id = uuid4()
            task = {"write_slots": SLOTS, "base_pack_id": None}
            designs = fixed_submission(case, "correct", source_id, task)["blueprints"]
            assert designs == fixed_submission(case, "defective", source_id, task)["blueprints"]
            assert len({design["misconception"] for design in designs}) >= 4
            assert case["misconceptions"].keys() <= set(SLOTS)
            correct, defective = (
                fixed_pack(case, variant, source_id) for variant in ("correct", "defective")
            )
            assert [a.slot for a, b in zip(correct.items, defective.items, strict=True)
                    if a != b] == [case["defect"]["slot"]]
            for pack in (correct, defective):
                assert Packs.matches_response_formats(request, pack)
                assert case["defect"]["reason"] not in pack.model_dump_json()
                for item in pack.items:
                    public = item.public()
                    formats.add(getattr(public, "response_type", "choice"))
                    assert public.source_refs[0].source_id == source_id
                    assert {"answer", "correct_key", "explanation", "findings"}.isdisjoint(
                        public.model_dump(),
                    )
    assert formats == {"choice", "prediction", "line_review", "ordering", "short", "multiple"}


@pytest.mark.parametrize(("name", "variant", "expected"), [
    ("py_stock", "generate", "ready"),
    ("en_cafe", "correct", "accepted"),
    ("en_cafe", "defective", "target_block"),
    ("java_queue", "defective", "false_accept"),
    ("math_scale", "defective", "other_block"),
    ("sql_sales", "defective", "target_block"),
    ("general_light", "generate", "blocked_unknown"),
])
def test_generation_study_uses_real_stage_inputs_and_keeps_labels_off_wire(
    database, name, variant, expected,
):
    case = generation_cases()[name]
    settings = Settings(
        database_url=database.url, model_configuration_mode="development", model_enabled=True,
        model_name="offline", model_protocol="openai_responses", model_api_key="fixture",
        model_base_url="https://fixture.invalid", model_context_tokens=131072,
        model_max_output_tokens=32768, delivery_enabled=True,
    )
    wires = []
    revise = variant == "generate"

    def respond(request):
        wire = json.loads(request.content)
        context = json.loads(next(responses_user_texts(wire)))
        assert case["defect"]["reason"] not in json.dumps(wire, ensure_ascii=False)
        if expected == "blocked_unknown":
            wires.append(wire)
            raise httpx.ReadTimeout("Unknown generation outcome", request=request)
        if "questions" in context:
            assert set(context) == {"objective", "node_title", "questions"}
            answers = []
            for slot, item in case["items"].items():
                answer = ({"selected_key": item["correct_key"]} if case["kind"] == "choice"
                          else {"response": item["response"]})
                answers.append({"slot": slot, **answer})
            value = {"answers": answers}
        elif "candidate" in context:
            assert "review_feedback" not in context and "blind_answers" not in context
            assert "five_distinct_slots" in context["host_checks"]
            assert "review_metrics" not in context
            if case["kind"] == "response":
                assert "reference_only allows free wording" in wire["instructions"]
                assert "Only prediction compares normalized output" in wire["instructions"]
            value = review()
            if expected == "other_block" and context["review_role"] == "curriculum":
                value["items"][0]["verdict"] = "reject"
            elif name == "sql_sales" and context["review_role"] == "adversarial":
                value["assessment_independence"] = "revise"
            elif (expected == "target_block" or revise and len(wires) < 8) and (
                context["review_role"] == case["defect"]["role"]
            ):
                for item in value["items"]:
                    if item["slot"] == case["defect"]["slot"]:
                        item["verdict"] = "revise"
        else:
            assert revise
            assert ("previous_document" in context) == bool(wires)
            label = "correct" if wires else "defective"
            value = fixed_submission(
                case, label, context["materials"][0]["source_id"], context["author_task"],
            )
            for design in value["blueprints"]:
                if design["slot"].startswith("practice_"):
                    design["misconception"] = context["practice_target"]["misconception"]
        wires.append(wire)
        result = responses_result(json.dumps(value))
        result["usage"]["input_tokens_details"] = {"cached_tokens": 7}
        return sse_response({"type": "response.completed", "response": result})

    output = StringIO()
    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(respond))
    report = run_study(case, variant, gateway, output, revise=revise)
    if expected == "blocked_unknown":
        assert not report["complete"] and len(wires) == 1
        assert report["usage"]["calls"] == 1 and report["usage"]["cache_percent"] is None
        assert json.loads(output.getvalue())["versions"][0]["stages"][0]["status"] == expected
        return
    assert report["complete"], report
    assert report["usage"]["calls"] == len(wires) == (16 if revise else 7)
    assert report["usage"]["cached_input"] == 7 * len(wires)
    assert json.loads(output.getvalue())["complete"]
    metrics = report["versions"][0]["review_metrics"]
    assert set(metrics) == set(REVIEW_ROLES)
    assert all(m["calls"] == 1 and m["cached_input"] == 7 for m in metrics.values())
    if expected == "target_block" and name != "sql_sales":
        target = metrics[case["defect"]["role"]]
        assert target["flagged_target_slot"] and target["unique_slots"] == [case["defect"]["slot"]]
    if variant == "correct" and expected == "accepted":
        assert not any(m["blocked_baseline"] for m in metrics.values())
    if revise:
        assert [row["status"] for row in report["versions"]] == ["changes_required", expected]
        assert report["versions"][1]["authored_slots"] == [case["defect"]["slot"]]
        assert report["versions"][1]["unrelated_change_rate"] == 0
        assert report["per_qualified_pack"]["calls"] == 16
        with database.transaction(snapshot=True) as conn:
            rows = generation_rows(conn, [UUID(version["pack"]) for version in report["versions"]])
        groups = summarize(rows, str.split)["groups"]
        assert groups["generation/initial"]["calls"] == groups["generation/revision"]["calls"] == 8
        assert groups["generation"]["miss"] == 16 * (11 - 7)
    else:
        assert report["review"] == expected
        if any(item.get("response", {}).get("type") == "short"
               for item in case["items"].values()):
            assert report["versions"][0]["blind_passed"] is None


def test_learning_path_stops_at_unknown_without_counting_a_free_or_delivered_course(database):
    settings = Settings(
        database_url=database.url, model_configuration_mode="development", model_enabled=True,
        model_name="offline", model_protocol="chat_completions", model_api_key="fixture",
        model_base_url="https://fixture.invalid", model_context_tokens=131072,
        model_max_output_tokens=32768, delivery_enabled=True, course_context_prewarm=False,
    )
    requests = []

    def unknown(request):
        requests.append(request.url.path)
        raise httpx.ReadTimeout("Interrupted course", request=request)

    output = StringIO()
    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(unknown))
    path = LearningPath(gateway, output, [2, 0.04, 2, 8], course="java_fares")
    path.run()
    report = json.loads(output.getvalue())
    assert requests == ["/chat/completions"]
    assert not report["sample_complete"] and report["stopped_at"] == "planning_route_incomplete"
    assert report["overall"]["unknown"] == report["overall"]["calls"] == 1
    assert report["overall"]["estimated_cost"] is None
    assert report["recorded_only"]["calls"] == 0
    assert not report["packs"] and not report["runs"]


def test_incomplete_receipts_and_overlapping_or_different_channels_do_not_score():
    first = sample(1, "first", "abc", 0)
    second = sample(2, "second", "xyz", 0)
    for change in ({"status": "unknown"}, {"usage": {"input_tokens": 6}},
                   {"dispatched_at": 2}, {"endpoint": "another"}):
        with pytest.raises(ValueError):
            summarize([first, {**second, **change}], list)


def test_study_has_independent_goals_and_executable_teaching_scripts():
    scripts = study_scripts()
    assert len({item["learner_goal"] for item in scripts.values()}) == len(scripts) == 31
    assert Counter(item["domain"] for item in scripts.values()) == {
        "Python": 5, "Java": 5, "SQL": 5, "数学": 5, "英语": 5, "通识": 6,
    }
    courses = [item for item in scripts.values() if item["nodes"][0]["turns"]]
    assert len(courses) == 12
    assert {item["material"] for item in scripts.values()} == {
        "none", "excerpt", "specified", "retrieval",
    }
    for course in courses:
        turns = [turn for node in course["nodes"] for turn in node["turns"]]
        assert 10 <= len(turns) <= 30 and len({turn["id"] for turn in turns}) == len(turns)
        assert all("结束本节" in node["turns"][-1]["text"] for node in course["nodes"])


def test_holdout_keeps_labels_counterexamples_and_host_findings_out_of_the_wire():
    gateway = ChatCompletionsGateway(Settings(
        model_configuration_mode="development", model_protocol="openai_responses",
        model_enabled=True, model_base_url="https://test.invalid", model_api_key="test",
        model_name="deepseek-flash", model_thinking="enabled", model_stage_thinking="{}",
        model_context_tokens=131072, model_max_output_tokens=8192,
    ))
    pairs = set()
    for case, label, task in (*holdout_tasks("all"), *holdout_tasks("collaboration")):
        role, _, wire = review_request(task, gateway)
        messages = json.dumps(wire["messages"], ensure_ascii=False)
        opposite = "correct" if label == "defective" else "defective"
        assert case["defect"] not in messages and case[opposite] not in messages
        assert not wire.get("tools") and "literal_conflicts" not in messages
        assert len(role.context_manifest["review_contract_checks"]) == 9
        tail = json.loads(wire["messages"][-1]["content"])
        assert tail["candidate"]["text"] == case[label]
        assert tail["turn_evidence"]["learner_messages"] == [case["question"]]
        assert ("closing_review" in tail) == bool(case.get("finish"))
        assert ("continuity_review" in tail) == bool(case.get("prior"))
        if "prior" in case:
            assert all(text in messages for text in case["prior"].values())
        assert "For each request_alignment" in messages
        pairs.add((case["name"], label))
    pilot = {(case["name"], label) for case, label, _ in holdout_tasks("pilot")}
    remaining = {(case["name"], label) for case, label, _ in holdout_tasks("remaining")}
    transfer = {(case["name"], label) for case, label, _ in holdout_tasks("transfer")}
    collaboration = {(case["name"], label) for case, label, _ in holdout_tasks("collaboration")}
    assert len(pairs) == 80 and len(collaboration) == 8 and len(pilot) == len(transfer) == 12
    assert transfer <= remaining
    assert pairs == pilot | remaining | collaboration and pilot.isdisjoint(remaining)
    assert collaboration.isdisjoint(pilot | remaining)


def test_effort_pairs_hold_review_inputs_and_rubrics_fixed():
    gateway = ChatCompletionsGateway(Settings(
        model_configuration_mode="development", model_protocol="openai_responses",
        model_enabled=True, model_base_url="https://api.deepseek.com", model_api_key="test",
        model_name="deepseek-flash", model_thinking="enabled", model_stage_thinking="{}",
        model_context_tokens=131072, model_max_output_tokens=8192,
    ))
    paired = {}
    for case, label, task, effort in holdout_cases("pilot", True):
        role, _, wire = review_request(task, gateway, effort=effort)
        body = chat_payload("openai_responses", wire)
        assert body.pop("reasoning") == {"effort": effort}
        body.pop("include", None)
        assert not body.get("tools") and "Private planner instructions" not in str(body)
        expected = {"request_time": 7, "route_scope": 8}.get(case["name"], 9)
        assert len(role.context_manifest["review_contract_checks"]) == expected
        pair = paired.setdefault((case["name"], label), {})
        assert effort not in pair
        pair[effort] = body
    assert len(paired) == 16
    assert all(pair["low"] == pair["none"] for pair in paired.values())
    assert Counter(next(iter(pair)) for pair in paired.values()) == {"none": 8, "low": 8}


def test_crossover_changes_only_effort_within_each_blind_candidate():
    gateway = ChatCompletionsGateway(Settings(
        model_configuration_mode="development", model_protocol="openai_responses",
        model_enabled=True, model_base_url="https://api.deepseek.com", model_api_key="test",
        model_name="deepseek-flash", model_thinking="enabled", model_stage_thinking="{}",
        model_context_tokens=131072, model_max_output_tokens=65536,
    ))
    groups = {}
    for case, label, task, effort in holdout_cases("pilot", False, crossover=True):
        role, policy, wire = review_request(task, gateway, effort=effort)
        body = chat_payload("openai_responses", wire)
        assert body.pop("reasoning") == {"effort": effort}
        assert policy["thinking"] == ("disabled" if effort == "none" else "enabled")
        body.pop("include", None)
        assert "Private planner instructions" not in str(body)
        key = (task["kind"], case["name"], label)
        baseline, sequence = groups.setdefault(key, (body, []))
        assert body == baseline
        sequence.append(effort)
        assert role.context_manifest["review_contract_checks"]
    assert len(groups) == 4
    for _, sequence in groups.values():
        assert len(sequence) == 11
        assert set(zip(sequence[:-1], sequence[1:], strict=True)) == {
            ("low", "low"), ("high", "high"), ("max", "max"), ("none", "none"),
            ("low", "high"), ("high", "low"), ("high", "max"), ("max", "high"),
            ("low", "none"), ("none", "low"),
        }


def test_transition_counts_do_not_import_previous_draft_or_average_percentages():
    rows = [
        {"kind": "planning", "case": name, "label": "correct", "effort": level,
         "previous_effort": previous, "call": {"usage": {
             "input_tokens": inputs, "input_tokens_details": {"cached_tokens": hits},
         }}}
        for name in ("one", "two")
        for previous, level, inputs, hits in (
            (None, "low", 100, 0), ("low", "high", 100, 30), ("high", "high", 200, 180),
            ("high", "low", 100, 90), ("low", "none", 200, 20),
        )
    ]
    totals = transition_usage(rows)
    assert totals["planning/new"] == {"calls": 4, "input": 600, "hit": 100, "miss": 500}
    assert totals["first"]["calls"] == totals["same"]["calls"] == totals["return"]["calls"] == 2


def test_route_review_context_is_bound_to_the_actual_patch_and_preserves_all_checks():
    _, _, task = next(row for row in planning_holdout() if row[0]["name"] == "route_scope")
    original = TeachingDelivery.review_role(task)
    required = original.context_manifest["review_contract_checks"]
    checks = [SimpleNamespace(code=key, verdict=(
        "changes_required" if key == "goal_coverage" else "accepted"
    )) for key in required]
    issues = [{"code": "extra_scope", "target_ref": "candidate.route.nodes.n2.objective"}]
    task["context_manifest"]["revision_checkpoint"] = revision_checkpoint(
        task, "first-review", checks, issues,
    )
    task["issues"] = issues
    content = json.dumps({"route_patch": {"nodes": {"n2": {"objective": "回答堂食或外带。"}}}})
    candidate = TeachingDelivery.candidate(task, content)
    messages = [*task["candidate_input"], {"role": "user", "content": json.dumps({
        "repair_strategy": "diagnostic", "issues": issues,
    })}]
    assert bind_revision_checkpoint(task, candidate, messages[1:], "next", content) is None
    assert bind_revision_checkpoint(task, candidate, messages, "next", candidate) is None
    checkpoint = bind_revision_checkpoint(task, candidate, messages, "next", content)
    task["context_manifest"]["revision_checkpoint"] = checkpoint
    task.update(candidate=candidate, candidate_input=messages, revision=2, candidate_call_id="next")
    role = TeachingDelivery.review_role(task)
    focus = json.loads(role.messages[-1]["content"])["revision_focus"]
    assert focus["changed"] == ["route.nodes.n2.objective"]
    assert focus["affected_nodes"] == ["n2"] and focus["recheck"] == ["goal_coverage"]
    assert role.context_manifest["review_contract_checks"] == required
    with pytest.raises(ValueError, match="assigned checks"):
        TeachingDelivery.adjudicate_review(task, role, json.dumps({
            "candidate_call_id": "c2", "checks": ["goal_coverage"],
        }))
    task["candidate_call_id"] = "unrelated"
    assert "revision_focus" not in TeachingDelivery.review_role(task).messages[-1]["content"]


@pytest.mark.integration
@pytest.mark.parametrize("case", ["general_signs", "general_fieldbook"])
def test_study_book_checks_the_bound_body_not_only_its_title(database, session, workflow, case):
    from uuid import uuid4

    from leornian.modules.learning.contracts import GoalInput

    script = study_scripts()[case]
    job = workflow.submit(session.token, str(uuid4()), GoalInput(title=script["title"]))
    with database.transaction(snapshot=True) as conn:
        event = conn.execute("SELECT event_id FROM platform.outbox WHERE job_id=%s",
                             (job.job_id,)).fetchone()
    workflow.process_goal(event["event_id"])
    goal = workflow.job(session.token, job.job_id).result_ref
    book = script["book"]
    binding, selection = select_study_book(
        database, Settings(database_url=database.url, model_enabled=False), session, goal, book,
    )
    route = []
    for chapter in book["chapters"]:
        body = next(item for item in selection.evidence
                    if item.text.removesuffix("\n") == chapter["text"])
        route.append(SimpleNamespace(
            key=chapter["title"], curriculum_chapters=[SimpleNamespace(title=chapter["title"])],
            material_citations=[SimpleNamespace(binding_id=binding.id,
                                                binding_revision=binding.revision,
                                                purpose="planning", ref=body.ref)],
        ))
    assert all(item["body_cited"] for item in check_book_citations(book, route, binding, selection))
    route[0].material_citations = route[1].material_citations
    first, second, *_ = check_book_citations(book, route, binding, selection)
    assert not first["body_cited"] and first["chapter_matched"] and second["body_cited"]


def test_holdout_stops_at_unknown_without_retry_or_success(tmp_path, monkeypatch):
    gateway = SimpleNamespace(settings=SimpleNamespace(model_name="test", model_protocol="test"))
    monkeypatch.setattr("evaluations.teaching_review.review_once", lambda *_: ("unknown", {}))
    path = tmp_path / "holdout.json"
    assert holdout("pilot", gateway, path) == 2
    report = json.loads(path.read_text(encoding="utf-8"))
    assert not report["complete"] and len(report["results"]) == 1
    assert report["quality"]["incomplete"] == [1, 1]
    with pytest.raises(FileExistsError):
        holdout("pilot", gateway, path)
