from evaluations.course_cache_boundary import probe_request
from evaluations.course_cache_gate import score
from evaluations.course_cache_live import shared_role_prefix
from evaluations.course_cache_tail import spans
from evaluations.python_debugging_live import summarize
from leornian.agent_runtime.context_compaction import CONTEXT_PREFIX, encode
from leornian.agent_runtime.course_prompt import SNAPSHOT_PREFIX
from leornian.bootstrap.node_turn_context import TEXT_TURN_RULES


def test_role_prefix_shares_only_public_facts_and_preserves_tools():
    def request(author):
        change = {"focus": {"node_key": "lesson"}}
        header = {"history": {"events": [{"change": change}]}}
        if author:
            change["material_demand"] = {"id": "author-only"}
        else:
            header["required_checks"] = ["review-only"]
        return {"messages": [
            {"role": "system", "content": TEXT_TURN_RULES.strip() + "\n\n" + (
                "author" if author else "reviewer"
            )},
            {"role": "user", "content": SNAPSHOT_PREFIX + encode(header)},
            {"role": "user", "content": CONTEXT_PREFIX + "{}" if author
             else encode({"turn_evidence": {}, "candidate": "draft"})},
        ], **({"tools": [{"name": "read"}]} if author else {})}

    author = shared_role_prefix(request(True))
    reviewer = shared_role_prefix(request(False))
    assert author["messages"][:2] == reviewer["messages"][:2]
    assert "author-only" in author["messages"][3]["content"] and "author-only" not in str(reviewer)
    assert "review-only" in reviewer["messages"][3]["content"] and "review-only" not in str(author)
    assert author["tools"] == request(True)["tools"] and "tools" not in reviewer
    assert reviewer["messages"][2] == {"role": "system", "content": "reviewer"}


def sample():
    turns = []
    for index in range(1, 5):
        calls = [{
            "call_id": f"{phase}-{index}", "step": step, "phase": phase,
            "status": "result_recorded", "http": 200, "cache_receipt_complete": True,
            "tokens": {"input": 10_000, "cached_input": 9500, "uncached_input": 500},
            "review_verdict": "accepted" if phase == "review" else None,
        } for step, phase in enumerate(("scope", "author", "review"), 1)]
        turns.append({
            "arm": "new", "round": index, "delivery": "accepted", "status": "succeeded",
            "correct": True, "expected": "原话", "answer": "原话", "calls": calls,
            "checks": [{"verdict": "accepted", "review_call_id": f"review-{index}"}],
        })
    return {"mode": "live", "turns": turns}


def test_gate_uses_exact_weighted_receipts_including_first_turn_and_extra_stages():
    report = sample()
    assert score(report, "new")["status"] == "passed"
    report["turns"][0]["calls"].insert(1, {
        **report["turns"][0]["calls"][0], "call_id": "checkpoint", "phase": "checkpoint",
        "tokens": {"input": 1, "cached_input": 0, "uncached_input": 1},
    })
    for step, call in enumerate(report["turns"][0]["calls"], 1):
        call["step"] = step
    measured = score(report, "new")
    assert measured["status"] == "below_target" and measured["measured_calls"] == 13
    assert round(measured["hit_percent"], 2) == 95
    assert measured["first_turn"] == {
        "input": 30_001, "cached_input": 28_500, "uncached_input": 1501,
        "measured_calls": 4, "hit_percent": round(100 * 28_500 / 30_001, 4),
    }
    assert measured["following_turns"] == {
        "input": 90_000, "cached_input": 85_500, "uncached_input": 4500,
        "measured_calls": 9, "hit_percent": 95,
    }


def test_long_course_separates_planning_and_never_counts_absent_usage_as_zero():
    first = {"stage": "tutor.v1", "phase": "author", "dispatched_at": "sent",
             "tokens": {"input": 10, "cached_input": 0, "uncached_input": 10, "output": 4}}
    later = {**first, "tokens": {"input": 90, "cached_input": 80, "uncached_input": 10,
                                 "output": 6}}
    runs = [
        {"node": None, "calls": [{**first, "phase": None, "stage": "planner.v1"}]},
        {"node": "lists", "calls": [first]},
        {"node": "lists", "calls": [later, {**first, "tokens": {}, "dispatched_at": None,
                                             "status": "not_sent"}]},
    ]
    result = summarize(runs)
    assert result["teaching"] == {
        "calls": 2, "input": 100, "peak_input": 90, "cached_input": 80,
        "uncached_input": 20, "output": 10, "cache_percent": 80,
        "unknown": 0, "not_sent": 1, "estimated_costs": None,
        "model_seconds": None, "tool_seconds": None,
    }
    assert result["overall"]["cache_percent"] == 72.73
    assert result["first_teaching_turn"]["cache_percent"] == 0
    assert result["later_teaching_turns"]["cache_percent"] == 88.89
    runs[-1]["calls"].append({**later, "phase": "review", "tokens": {}, "status": "unknown"})
    result = summarize(runs)
    assert result["overall"]["calls"] == 4 and result["overall"]["cache_percent"] is None
    assert result["overall"]["peak_input"] is None
    assert result["overall"]["unknown"] == 1
    assert result["phases"]["author"]["cache_percent"] == 80
    runs.append({"node": "next", "resumed": True,
                 "calls": [later, {**first, "phase": "handoff_repair"}]})
    result = summarize(runs)
    assert result["node_transitions"] == result["resumed_turns"]
    assert result["node_transitions"]["calls"] == 2
    assert result["same_node_followups"]["cache_percent"] is None
    assert result["teaching_repairs"]["calls"] == 1


def test_gate_never_passes_unknown_unreviewed_or_warm_only_inputs():
    for change in ("unknown", "review", "frozen", "warm", "gap", "duplicate"):
        report = sample()
        first = report["turns"][0]
        if change == "unknown":
            first["calls"][0]["status"] = "unknown"
        elif change == "review":
            first["checks"] = []
        elif change == "frozen":
            report["mode"] = "frozen"
        elif change == "warm":
            report["turns"].pop(0)
        elif change == "gap":
            first["calls"][-1]["step"] += 1
        else:
            first["calls"].append(first["calls"][0])
        result = score(report, "new")
        assert result["status"] == "incomplete" and result["hit_percent"] is None
        assert result["following_turns"]["hit_percent"] is None


def test_history_comparison_checks_the_actual_layout_of_each_author_and_reviewer():
    report = {**sample(), "comparison": "v4-v5"}
    for turn in report["turns"]:
        for call in turn["calls"]:
            call["layout"] = ("course-snapshot.v4" if call["phase"] == "scope"
                              else "course-history.v5")
    assert score(report, "new")["status"] == "passed"
    report["turns"][1]["calls"][-1]["layout"] = "stable-evidence.v2"
    failed = score(report, "new")
    assert failed["reasons"] == ["unexpected_wire_layout"]
    assert failed["first_turn"]["hit_percent"] == 95
    assert failed["following_turns"]["hit_percent"] is None and failed["hit_percent"] is None


def test_boundary_probe_isolates_only_first_tail_marker_and_never_scores_as_teaching():
    source = {"messages": [{"role": "system", "content": "role"}, {"role": "user", "content": "s"},
                           {"role": "user", "content": "original"}]}
    evidence = [{"role": "user", "content": content} for content in ("first", "second", "third")]
    previous = []
    for count in (1, 2, 3):
        a = probe_request(source, evidence, "arm", changed=False, count=count)["messages"]
        b = probe_request(source, evidence, "arm", changed=True, count=count)["messages"]
        assert a[:len(previous)] == previous and a[:2] == b[:2] and a[3:] == b[3:]
        assert a[2]["content"] == "A\nfirst" and b[2]["content"] == "ABC"[count - 1] + "\nfirst"
        previous = a
    assert source["messages"][0]["content"] == "role"
    assert score({**sample(), "mode": "boundary_probe"}, "new")["status"] == "incomplete"


def test_indexed_candidate_never_scores_a_fallback_as_v6():
    comparison = {**sample(), "comparison": "v5-v6"}
    for turn in comparison["turns"]:
        for call in turn["calls"]:
            call["layout"] = ("indexed-history.v6" if call["phase"] != "scope"
                              else "course-snapshot.v4")
    assert score(comparison, "new")["status"] == "passed"
    comparison["turns"][-1]["calls"][1]["layout"] = "course-history.v5"
    assert score(comparison, "new")["reasons"] == ["unexpected_wire_layout"]


def test_role_journal_comparison_requires_scope_layout_and_actual_append():
    comparison = {**sample(), "comparison": "v6-v7"}
    for turn in comparison["turns"]:
        for call in turn["calls"]:
            call.update(layout="role-journal.v7", journal={"action": "base"})
    assert score(comparison, "new")["reasons"] == ["journal_append_not_observed"]
    comparison["turns"][1]["calls"][1]["journal"]["action"] = "append"
    assert score(comparison, "new")["status"] == "passed"
    comparison["turns"][1]["calls"][0]["layout"] = "course-snapshot.v4"
    assert score(comparison, "new")["reasons"] == ["unexpected_wire_layout"]


def test_offline_attribution_matches_rolling_rows_by_id_not_by_position():
    original = {"history": [{"turn_id": "old", "tutor_excerpt": "old"},
                             {"turn_id": "keep", "tutor_excerpt": "kept"}]}
    row = {"turn_id": "new", "tutor_excerpt": "kept", "optional": None}
    current = {"history": [original["history"][1], row]}
    text = encode(current)
    assert [(text[start:end], tag) for start, end, tag, _ in spans(current, original, 0)] == [
        (encode(original["history"][1]), "same_field"), (encode("kept"), "content"),
    ]
