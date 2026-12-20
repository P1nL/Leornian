"""Compare saved retrieval receipts against exact, versioned evidence, without model calls."""

import argparse
import json
from pathlib import Path

from leornian.modules.knowledge.material_contracts import MaterialRef
from leornian.modules.knowledge.materials import digest
from leornian.vendor.deeptutor.dataset import load_dataset
from leornian.vendor.deeptutor.metrics import aggregate_query_metrics, evaluate_hits


def identity(ref):
    return (ref.document_id, ref.document_revision, ref.block_id)


def evidence(row):
    ref = MaterialRef.model_validate(row["ref"])
    text = row["text"]
    if len(text) != ref.span.end - ref.span.start or digest(text) != ref.content_digest:
        raise ValueError("Excerpt and receipt range/digest disagree")
    return ref, text


def compare(dataset, references, runs, k, negatives=()):
    results = {}
    cases = {case.id for case in dataset.cases}
    if set(references) != cases or cases.intersection(negatives):
        raise ValueError("Every positive case needs exact gold refs; negatives must be separate")
    for name, run in runs.items():
        if set(run) != cases | set(negatives):
            raise ValueError(f"{name}: query receipts are missing or unexpected")
        rows = []
        for case in dataset.cases:
            gold = [evidence(row) for row in references[case.id]]
            if [text.strip() for _, text in gold] != case.gold or len(
                {(identity(r), r.span.start, r.span.end) for r, _ in gold}
            ) != len(gold):
                raise ValueError(f"{case.id}: gold excerpts must match their unique references")
            hits = []
            for ref, text in map(evidence, run[case.id]):
                hits.append(
                    {
                        i
                        for i, (g, t) in enumerate(gold)
                        if identity(ref) == identity(g)
                        and ref.span.start <= g.span.start < g.span.end <= ref.span.end
                        and text[g.span.start - ref.span.start : g.span.end - ref.span.start] == t
                    }
                )
            rows.append(evaluate_hits(case.id, hits, len(gold), k))
        results[name] = {
            "aggregate": aggregate_query_metrics(rows, k),
            "queries": {r.query_id: r.to_dict() for r in rows},
            "unexpected_hits": {q: len(run[q]) for q in negatives},
        }
    baseline = next(iter(results.values()))
    return {
        "runs": results,
        "change_from_first": {
            name: {
                q: {
                    metric: round(score[metric] - baseline["queries"][q][metric], 4)
                    for metric in (f"recall@{k}", f"ndcg@{k}", "mrr")
                }
                for q, score in run["queries"].items()
            }
            for name, run in results.items()
        },
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset")
    p.add_argument("receipts", type=Path)
    p.add_argument("-k", type=int, default=5)
    a = p.parse_args()
    payload = json.loads(a.receipts.read_text(encoding="utf-8"))
    print(
        json.dumps(
            compare(
                load_dataset(a.dataset),
                payload["gold"],
                payload["runs"],
                a.k,
                payload.get("negatives", []),
            ),
            ensure_ascii=False,
            indent=2,
        )
    )
