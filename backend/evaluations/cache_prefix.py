"""Measure chronological prefix reuse from isolated course runs, without sending requests."""

import argparse
import json
import os
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from evaluations.course_cache_visibility import repeated_tokens
from evaluations.planning_cache import prefix_tokens, wire_parts
from leornian.agent_runtime.usage_view import receipt_tokens
from leornian.platform.database import Database
from leornian.vendor.deeptutor.model_wire import chat_payload


def tool_contract(request):
    if not request.get("tools"):
        return ()
    protocol = request.get("_wire_protocol", "chat_completions.v1").removesuffix(".v1")
    wire = chat_payload(protocol, request)
    definitions = json.dumps(wire["tools"], ensure_ascii=False, separators=(",", ":"))
    return definitions, json.dumps(wire.get("tool_choice", "auto"), sort_keys=True)


def measure(rows, tokenize):
    history = defaultdict(list)
    windows = set()
    channel = None
    recorded = None
    for row in rows:
        request = row["request"]
        identity = (row["endpoint"], request["model"], request.get("_wire_protocol"))
        if channel is not None and identity != channel:
            raise ValueError("Separate different channels and models.")
        channel = identity
        if (row["status"] != "result_recorded" or row["http_status"] != 200
                or row["recorded_at"] is None or row["dispatched_at"] is None
                or row["recorded_at"] < row["dispatched_at"]
                or (recorded is not None and recorded > row["dispatched_at"])):
            raise ValueError("Expected sequential completed calls with known receipts.")
        recorded = row["recorded_at"]
        tokens = receipt_tokens(row["usage"])
        if not {"input", "cached_input", "output"} <= tokens.keys() or not (
            0 <= tokens["cached_input"] <= tokens["input"] and tokens["input"]
        ):
            raise ValueError("Incomplete or inconsistent token receipt.")
        prompt, hit = tokens["input"], tokens["cached_input"]
        tools = []
        try:
            contract = tool_contract(request)
            if contract:
                tools = tokenize(contract[0])
            parts = wire_parts({**request, "tools": []}, tokenize)
        except ValueError:
            # Tool results can prevent text-prefix comparison while definitions are measurable.
            yield row, Counter(calls=1, input=prompt, hit=hit, miss=prompt - hit,
                               output=tokens["output"], tool_tokens=len(tools), unsupported=1)
            continue
        if contract:
            parts.insert(0, ("tools", tools))
        same = repeat = cross = 0
        fixture = row.get("fixture", row["course"])
        for course, prior_fixture, prior in history[contract]:
            match = prefix_tokens(prior, parts)
            if course == row["course"]:
                same = max(same, match)
            elif prior_fixture == fixture:
                repeat = max(repeat, match)
            else:
                cross = max(cross, match)
        prefix = max(same, repeat, cross)
        visible = repeated = 0
        for _, ids in parts:
            repeated += repeated_tokens(ids[max(0, prefix - visible):], windows)
            visible += len(ids)
        yield row, Counter(
            calls=1, input=prompt, hit=hit, miss=prompt - hit, output=tokens["output"],
            tool_tokens=len(tools),
            visible=visible, same=same, repeat=repeat, cross=cross, prefix=prefix,
            tail=visible - prefix,
            repeated=repeated, unmatched=visible - prefix - repeated,
            comparable_hit=hit if prefix else 0, no_prefix_hit=hit if not prefix else 0,
            covered=min(prefix, hit), gap=max(0, prefix - hit), over=max(0, hit - prefix),
        )
        history[contract].append((row["course"], fixture, parts))
        for _, ids in parts:
            windows.update(tuple(ids[index:index + 32]) for index in range(len(ids) - 31))


def rates(counts):
    prefix = counts["prefix"]
    return {
        **counts, "hit_pct": round(100 * counts["hit"] / counts["input"], 2),
        "utilization_pct": round(100 * counts["comparable_hit"] / prefix, 2) if prefix else None,
        "covered_pct": round(100 * counts["covered"] / prefix, 2) if prefix else None,
    }


def summarize(rows, tokenize):
    totals = defaultdict(Counter)
    calls = []
    first = set()
    for row, stats in measure(rows, tokenize):
        course, section, phase = row["course"], row["section"], row["phase"]
        scope = (course, section, phase)
        position = "later" if scope in first else "first"
        first.add(scope)
        origin = ("unsupported" if stats["unsupported"] else "unseen" if not stats["prefix"]
                  else "within" if stats["same"] == stats["prefix"]
                  else "cross" if stats["cross"] == stats["prefix"] else "repeat")
        keys = ["all", section, f"{section}/{phase}", f"{section}/phase_{position}",
                f"{section}/best_{origin}", f"{course}/{section}",
                f"material:{row['material']}/{section}"]
        if section == "teaching":
            keys.append("teaching/turn_first" if row["turn"] == 1 else "teaching/turn_later")
        if section == "generation":
            keys.append("generation/initial" if row["turn"] == 1 else "generation/revision")
            if phase == "item_review.v1":
                keys.append(f"generation/review/{row['item_role']}")
        for key in keys:
            totals[key].update(stats)
        calls.append({"id": str(row["id"]), "course": course, "phase": phase,
                      "turn": row["turn"], "origin": origin, **rates(stats)})
        if section == "generation":
            calls[-1].update(pack=row["pack"], item_role=row["item_role"])
    return {"groups": {key: rates(value) for key, value in totals.items()}, "calls": calls}


def course_rows(conn, reports):
    runs = {}
    expected = set()
    if len({report.get("scope", "course") for report in reports}) > 1:
        raise ValueError("Do not pool sampled turns, planning-only and full-course reports.")
    for report in reports:
        course = report["conversation"]
        turn = 0
        for run in report["runs"]:
            if run["run"] in runs:
                raise ValueError("Duplicate run in study.")
            if run["node"] is not None:
                turn += 1
            section = "planning" if run["node"] is None else "teaching"
            runs[run["run"]] = {
                "course": course, "section": section, "turn": turn,
                "material": report.get("material", "unspecified"),
                "fixture": report.get("fixture") or course,
            }
            expected.update((run["run"], str(item["id"])) for item in run["calls"]
                            if item["dispatched_at"] is not None)
    rows = conn.execute(
        "WITH selected AS ("
        " SELECT r.id,r.actor_id,r.scope_id,r.created_at,r.completed_at,t.material_demand_id "
        " FROM runtime.runs r JOIN tutor.turns t ON t.id=r.input_ref"
        " AND t.conversation_id=r.scope_id"
        " WHERE r.id=ANY(%s::uuid[])"
        "), linked AS ("
        " SELECT id AS owner,scope_id,id FROM selected UNION ALL"
        " SELECT s.id,s.scope_id,m.id FROM selected s JOIN knowledge.material_searches search"
        " ON search.actor_id=s.actor_id AND search.request->>'demand_id'=s.material_demand_id::text"
        " JOIN runtime.runs m ON m.scope_id=search.id AND m.actor_id=s.actor_id"
        " AND m.policy_version='material_check.v1' AND m.created_at>=s.created_at"
        " AND m.created_at<=s.completed_at"
        ") SELECT linked.owner,linked.scope_id,c.id,c.run_id,c.request,c.usage,c.endpoint,"
        "c.status,c.http_status,c.dispatched_at,c.recorded_at,"
        "c.context_manifest->>'course_phase' AS phase,c.policy_snapshot->>'stage' AS stage,"
        "c.context_manifest->>'planning_prompt_layout' AS planning_layout,"
        "c.context_manifest->>'course_prompt_layout' AS layout "
        "FROM linked JOIN runtime.external_calls c ON c.run_id=linked.id "
        "WHERE c.dispatched_at IS NOT NULL ORDER BY c.dispatched_at,c.step,c.id", (list(runs),),
    ).fetchall()
    primary = {(str(row["run_id"]), str(row["id"])) for row in rows
               if row["owner"] == row["run_id"]}
    if not rows or primary != expected or len({row["id"] for row in rows}) != len(rows):
        raise ValueError("The selected runs and the reported calls differ.")
    for field, phases in (("planning_layout", {None}), ("layout", {"author", "review"})):
        layouts = {row[field] for row in rows if row["phase"] in phases and row[field]}
        if len(layouts) > 1:
            raise ValueError("Separate different prompt versions.")
    for row in rows:
        row.update(runs[str(row["owner"])])
        if str(row["scope_id"]) != row["course"]:
            raise ValueError("Reported course does not own the selected run.")
        row["phase"] = row["phase"] or row["stage"]
    return rows


def generation_rows(conn, pack_ids):
    """Read each requested pack version's stage runs and its own material checks."""
    if len(set(pack_ids)) != len(pack_ids):
        raise ValueError("Duplicate pack in study.")
    rows = conn.execute(
        """
        WITH stages AS (
            SELECT p.id AS pack_id, p.actor_id, p.revision, r.scope_id, r.id AS run_id,
                   s.role, r.policy_version, r.created_at,
                   'item-pack:' || p.id || ':' || s.role AS consumer,
                   CASE WHEN p.material_context->'author_citations' <> '[]'::jsonb
                        THEN 'bound' ELSE 'sources' END AS material
            FROM item_bank.packs p JOIN item_bank.stages s ON s.pack_id=p.id
            JOIN runtime.runs r ON r.id=s.run_id AND r.actor_id=p.actor_id
            WHERE p.id=ANY(%s::uuid[])
        ), linked AS (
            SELECT run_id AS owner,run_id,policy_version AS phase FROM stages
            UNION ALL
            SELECT s.run_id, m.id, m.policy_version FROM stages s
            JOIN knowledge.material_demands d ON d.actor_id=s.actor_id
                AND d.consumer_ref IN (s.consumer, s.consumer || ':semantic-goal.v1')
            JOIN knowledge.material_searches search ON search.actor_id=s.actor_id
                AND search.request->>'demand_id'=d.id::text
            JOIN runtime.runs m ON m.scope_id=search.id AND m.actor_id=s.actor_id
                AND m.policy_version='material_check.v1' AND m.created_at>=s.created_at
        )
        SELECT c.id,c.request,c.usage,c.endpoint,c.status,c.http_status,
               c.dispatched_at,c.recorded_at,
               s.scope_id::text AS course,s.pack_id::text AS pack,s.revision AS turn,s.material,
               'generation' AS section,s.role AS item_role,l.phase,
               c.context_manifest->>'item_prompt_layout' AS layout
        FROM linked l JOIN stages s ON s.run_id=l.owner
        JOIN runtime.external_calls c ON c.run_id=l.run_id
        WHERE c.dispatched_at IS NOT NULL ORDER BY c.dispatched_at,c.step,c.id
        """,
        (pack_ids,),
    ).fetchall()
    selected = {row["pack"] for row in rows if row["phase"] != "material_check.v1"}
    if selected != {str(pack_id) for pack_id in pack_ids}:
        raise ValueError("Missing generation calls for a selected pack.")
    if len({row["layout"] for row in rows if row["layout"]}) > 1:
        raise ValueError("Separate different item prompt versions.")
    return rows


def study_results(reports, groups):
    teaching = [run for report in reports for run in report["runs"] if run["node"] is not None]
    published = sum(run.get("delivery") == "accepted" and run.get("status") == "succeeded"
                    for run in teaching)
    result = {
        "scope": reports[0].get("scope", "course"), "sessions": len(reports),
        "distinct_scripts": len({report.get("fixture") or report["conversation"]
                                 for report in reports}),
        "completed_courses": sum(bool(report.get("complete")) for report in reports),
        "completed_samples": sum(bool(report.get("sample_complete")) for report in reports),
        "attempted_turns": len(teaching), "published_turns": published,
    }
    if published:
        result["per_published_turn"] = {
            key: round(groups["teaching"][key] / published, 2)
            for key in ("calls", "miss", "output")
        }
        if all("elapsed_seconds" in run for run in teaching):
            result["per_published_turn"]["seconds"] = round(
                sum(run["elapsed_seconds"] for run in teaching) / published, 2,
            )
    return result


def main():
    from tokenizers import Tokenizer

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", nargs="*", type=Path)
    parser.add_argument("--pack", action="append", type=UUID, help="Exact item pack version ID")
    parser.add_argument("--tokenizer", type=Path, required=True)
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    if not args.reports and not args.pack:
        parser.error("Select course reports or one or more --pack IDs.")
    url = os.environ["LEORNIAN_TEST_DATABASE_URL"]
    target = urlsplit(url)
    if target.hostname not in {"127.0.0.1", "localhost"} or target.path != "/leornian_test":
        parser.error("Only local leornian_test is accepted.")
    reports = [json.loads(path.read_text(encoding="utf-8")) for path in args.reports]
    with Database(url).transaction(snapshot=True) as conn:
        rows = course_rows(conn, reports) if reports else []
        if args.pack:
            rows.extend(generation_rows(conn, args.pack))
            if len({row["id"] for row in rows}) != len(rows):
                raise ValueError("The same call occurs more than once.")
            rows.sort(key=lambda row: (row["dispatched_at"], row["id"]))
    tokenizer = Tokenizer.from_file(str(args.tokenizer))
    result = summarize(rows, lambda text: tokenizer.encode(text, add_special_tokens=False).ids)
    result["study"] = (
        study_results(reports, result["groups"]) if reports else {"scope": "generation"}
    )
    if args.pack:
        result["study"]["pack_versions"] = len(args.pack)
    if not args.details:
        del result["calls"]
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
