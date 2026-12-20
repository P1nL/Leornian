"""Prepare answer-blind memory comparisons, and score answers in a separate step."""

import argparse
import json
from datetime import datetime
from pathlib import Path

from leornian.modules.knowledge.retrieval import terms

DATA = Path(__file__).with_name("dt_memory_cases.jsonl")


def read_cases():
    return [
        json.loads(line) for line in DATA.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


def inputs(case, method, budget, archive=None):
    cutoff = min(datetime.fromisoformat(case[k]) for k in ("question_time", "memory_as_of"))
    history = sorted(
        (r for r in case["history"] if datetime.fromisoformat(r["timestamp"]) <= cutoff),
        key=lambda r: datetime.fromisoformat(r["timestamp"]),
        reverse=True,
    )
    if method == "summary":
        if archive is None:
            raise ValueError("Supply independently generated as-of summaries")
        visible = {r["id"] for r in history}
        history = []
        for row in archive.get(case["case_id"], []):
            if (
                datetime.fromisoformat(row["timestamp"]) <= cutoff
                and row["source_ids"]
                and set(row["source_ids"]) <= visible
            ):
                history.append({k: row[k] for k in ("id", "timestamp", "text", "source_ids")})
    if method == "lexical":
        query = set(terms(case["query"]))
        history.sort(key=lambda h: -len(query.intersection(terms(h["text"]))))
    kept = []
    for r in history:
        row = {k: r[k] for k in ("id", "timestamp", "text", "source_ids") if k in r}
        if len(json.dumps([*kept, row], ensure_ascii=False)) <= budget:
            kept.append(row)
    return {"case_id": case["case_id"], "question": case["query"], "history": kept}


def classify(case, response, visible):
    if response is None:
        return "missing_response"
    answer = response["answer"].strip().casefold()
    ids = set(response["evidence_ids"])
    if response["abstained"]:
        if answer or ids:
            return "misremembered"
        return "missed" if case["answerable"] else "abstained"
    if not case["answerable"] or not answer:
        return "misremembered"
    if not ids <= set(visible) or ids != set(case["evidence_ids"]):
        return "misapplied"
    aliases = {
        s.strip().casefold() for s in (case["expected_answer"], *case.get("answer_aliases", []))
    }
    return "correct" if answer in aliases else "needs_human_review"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--method", choices=["recent", "lexical", "summary"], default="recent")
    p.add_argument(
        "--archive", type=Path, help="Independent summaries, timestamps and original source IDs"
    )
    p.add_argument("--budget", type=int, default=800)
    p.add_argument("--answers", type=Path)
    a = p.parse_args()
    answers = json.loads(a.answers.read_text(encoding="utf-8")) if a.answers else None
    for case in read_cases():
        frame = inputs(
            case,
            a.method,
            a.budget,
            json.loads(a.archive.read_text(encoding="utf-8")) if a.archive else None,
        )
        print(
            json.dumps(
                frame
                if answers is None
                else {
                    "case_id": case["case_id"],
                    "result": classify(
                        case,
                        answers.get(case["case_id"]),
                        [i for r in frame["history"] for i in r.get("source_ids", [r["id"]])],
                    ),
                },
                ensure_ascii=False,
            )
        )
