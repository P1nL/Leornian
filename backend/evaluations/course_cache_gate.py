"""Score one arm of the four-turn live course benchmark from provider receipts."""

import argparse
import json
from pathlib import Path

from leornian.agent_runtime.course_journal import FAMILIES, JOURNAL_LAYOUT
from leornian.agent_runtime.course_prompt import (
    HISTORY_LAYOUT,
    HISTORY_PHASES,
    INDEXED_HISTORY_LAYOUT,
    SNAPSHOT_LAYOUT,
)

TARGET_PERCENT = 95
EXPECTED_ROUNDS = [1, 2, 3, 4]


def score(report, arm):
    turns = [turn for turn in report["turns"] if turn.get("arm") == arm]
    reasons = []
    layouts = {"v4-v5": (SNAPSHOT_LAYOUT, HISTORY_LAYOUT),
               "v5-v6": (HISTORY_LAYOUT, INDEXED_HISTORY_LAYOUT)}.get(report.get("comparison"))
    expected_layout = layouts[arm == "new"] if layouts else None
    expected_phases = {"scope", "author", "review"}
    if report.get("comparison") == "v17-roles":
        expected_layout = "append-only-history.v17"
        expected_phases = {"author", "review"}
    live = report.get("mode") in {"live", "reverse"}
    rounds = [turn.get("round") for turn in turns]
    first_complete = live and rounds[:1] == [1] and rounds.count(1) == 1
    if not live or rounds != EXPECTED_ROUNDS:
        reasons.append("not_four_complete_live_rounds")
    seen = set()
    windows = {key: {"input": 0, "cached_input": 0, "uncached_input": 0, "measured_calls": 0}
               for key in ("first_turn", "following_turns")}
    for turn in turns:
        previous_errors = len(reasons)
        window = windows["first_turn" if turn.get("round") == 1 else "following_turns"]
        calls = turn.get("calls", [])
        reviews = [call for call in calls if call.get("phase") in {
            "review", "re_review", "review_format_repair",
        }]
        if [call.get("step") for call in calls] != list(range(1, len(calls) + 1)):
            reasons.append("nonconsecutive_dispatches")
        if not (
            turn.get("status") == "succeeded" and turn.get("delivery") == "accepted"
            and turn.get("correct") is True and turn.get("expected")
            and turn["expected"] in (turn.get("answer") or "")
            and expected_phases <= {call.get("phase") for call in calls}
            and reviews and reviews[-1].get("review_verdict") == "accepted"
            and any(check.get("verdict") == "accepted"
                    and str(check.get("review_call_id")) == reviews[-1].get("call_id")
                    for check in turn.get("checks", []))
        ):
            reasons.append("delivery_or_review_incomplete")
        for call in calls:
            tokens = call.get("tokens") or {}
            if report.get("comparison") == "v6-v7" and call.get("phase") in FAMILIES:
                expected = (JOURNAL_LAYOUT if arm == "new" else
                            SNAPSHOT_LAYOUT if FAMILIES[call["phase"]] == "scope" else
                            INDEXED_HISTORY_LAYOUT)
                if call.get("layout") != expected:
                    reasons.append("unexpected_wire_layout")
            if (expected_layout and call.get("phase") in HISTORY_PHASES
                    and call.get("layout") != expected_layout):
                reasons.append("unexpected_wire_layout")
            values = [tokens.get(key) for key in ("input", "cached_input", "uncached_input")]
            call_id = call.get("call_id")
            known = ((call.get("status") == "result_recorded" and call.get("http") == 200)
                     or (call.get("status") == "failed_known"
                         and isinstance(call.get("http"), int) and call["http"] >= 400))
            if (not call_id or call_id in seen or not known
                    or not call.get("cache_receipt_complete")
                    or not all(type(value) is int and value >= 0 for value in values)
                    or values[0] != values[1] + values[2]):
                reasons.append("missing_or_invalid_receipt")
                continue
            seen.add(call_id)
            for key in ("input", "cached_input", "uncached_input"):
                window[key] += tokens[key]
            window["measured_calls"] += 1
        if turn.get("round") == 1 and len(reasons) != previous_errors:
            first_complete = False
    inputs = sum(part["input"] for part in windows.values())
    hits = sum(part["cached_input"] for part in windows.values())
    if not inputs:
        reasons.append("no_measured_input")
    if (report.get("comparison") == "v6-v7" and arm == "new"
            and not any(call.get("journal", {}).get("action") == "append"
                        for turn in turns for call in turn.get("calls", []))):
        reasons.append("journal_append_not_observed")
    status = ("incomplete" if reasons else
              "passed" if 100 * hits >= TARGET_PERCENT * inputs else "below_target")
    for name, part in windows.items():
        complete = first_complete if name == "first_turn" else not reasons
        part["hit_percent"] = (round(100 * part["cached_input"] / part["input"], 4)
                               if complete and part["input"] else None)
    return {
        "status": status, "target_percent": TARGET_PERCENT,
        "reasons": sorted(set(reasons)), "measured_calls": len(seen),
        "input": inputs, "cached_input": hits, "uncached_input": inputs - hits, **windows,
        "hit_percent": None if reasons else round(100 * hits / inputs, 4),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--arm", choices=("old", "new"), default="new")
    args = parser.parse_args()
    result = score(json.loads(args.report.read_text(encoding="utf-8")), args.arm)
    print(json.dumps(result, ensure_ascii=False))
    return {"passed": 0, "below_target": 1, "incomplete": 2}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
