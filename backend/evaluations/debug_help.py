"""Blind, chronological comparison on an explicitly selected local learner export."""

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

import httpx
from pydantic import AwareDatetime, StringConstraints, model_validator

from leornian.modules.tutor.debug_help import debugging_default
from leornian.shared_kernel.contracts import Contract

Mode = Literal["hint", "example", "wait"]
Key = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Choice(Contract):
    id: Key
    conversation_id: Key
    node_key: Key
    created_at: AwareDatetime
    available_at: AwareDatetime
    quote: Key
    mode: Literal["hint", "example", "wait", "clear"]
    scope: Literal["request", "once", "standing"]

    @model_validator(mode="after")
    def time_order(self):
        if self.available_at < self.created_at:
            raise ValueError("The checked choice cannot predate its learner turn.")
        if self.mode == "clear" and self.scope != "standing":
            raise ValueError("Only an explicit reset can clear the debugging default.")
        return self


class Probe(Contract):
    id: Key
    conversation_id: Key
    node_key: Key
    decision_at: AwareDatetime
    request: Key  # Debugging request that does not yet state how to help.
    expressed_at: AwareDatetime
    expressed_quote: Key  # Later voluntary learner statement, never sent to either predictor.
    expected: Mode

    @model_validator(mode="after")
    def held_out(self):
        if self.expressed_at <= self.decision_at:
            raise ValueError("Expected mode must come from a later learner statement.")
        return self


class Learner(Contract):
    learner: Key  # Pseudonym within this dataset.
    history: list[Choice]
    probes: list[Probe]

    @model_validator(mode="after")
    def unique_events(self):
        for rows in (self.history, self.probes):
            if len({row.id for row in rows}) != len(rows):
                raise ValueError("Duplicate history turn or probe for this learner.")
        return self


class Dataset(Contract):
    origin: Literal["approved_learner_export", "scripted_fixture"]
    consent_ref: Key | None = None  # Scope must cover this local comparison.
    learners: list[Learner]

    @model_validator(mode="after")
    def provenance(self):
        if self.origin == "approved_learner_export" and not self.consent_ref:
            raise ValueError("A real export needs a reference to its comparison permission.")
        if len({group.learner for group in self.learners}) != len(self.learners):
            raise ValueError("Each learner must appear in one group.")
        return self


class Prediction(Contract):
    mode: Literal["hint", "example", "wait", "abstain"]


def local_prediction(client, history, *, question, before):
    """One fresh bank per learner/cutoff: a later probe can never leak into an earlier one."""
    if not history:
        return None
    bank_id = f"leornian-eval-{uuid4().hex}"
    bank = f"/v1/default/banks/{bank_id}"
    client.put(bank, json={"name": "Leornian offline debugging comparison"}).raise_for_status()
    try:
        items = [{
            "document_id": row.id, "timestamp": row.created_at.isoformat(),
            "content": json.dumps({"learner_quote": row.quote, "conversation": row.conversation_id,
                                   "lesson": row.node_key, "scope": row.scope, "mode": row.mode},
                                  ensure_ascii=False),
            "context": "learner's checked debugging help choice",
        } for row in history]
        receipt = client.post(bank + "/memories", json={"items": items, "async": False}
                              ).raise_for_status().json()
        if (receipt["success"] is not True or receipt["bank_id"] != bank_id
                or receipt["items_count"] != len(items) or receipt["async"]):
            raise ValueError("Missing synchronous retain receipt; no comparison scored.")
        query = (
            f"At {before.isoformat()} a learner asks for debugging help: "
            f"{json.dumps(question, ensure_ascii=False)}. Choose a default from their prior "
            "debugging choices. Respect their latest explicit standing request or reset. Treat "
            "one-off exceptions as temporary; otherwise use consistent recent choices across "
            "lessons or abstain. Never infer from silence or a suggested option."
        )
        result = client.post(bank + "/reflect", json={
            "query": query, "response_schema": Prediction.model_json_schema(),
        }).raise_for_status().json()
        mode = Prediction.model_validate(result["structured_output"]).mode
    except (httpx.HTTPError, ValueError, KeyError) as error:
        raise RuntimeError(f"Inspect incomplete comparison bank {bank_id} before retry.") from error
    client.delete(bank).raise_for_status()
    return None if mode == "abstain" else mode


def measure(dataset, predict=None):
    names = ("native", "hindsight") if predict else ("native",)
    scores = {name: Counter(eligible=0, matched=0, repeat_matched=0, wrong_help=0,
                            missed_help=0, abstained=0) for name in names}
    by_learner = {}
    for group in dataset.learners:
        individual = {name: Counter() for name in names}
        for case in group.probes:
            # The target lesson, all later lessons and choices unavailable at decision time
            # are withheld, even if a caller shuffled the input.
            prefix = sorted((row for row in group.history if row.available_at < case.decision_at
                             and (row.conversation_id, row.node_key) != (
                                 case.conversation_id, case.node_key)),
                            key=lambda row: (row.created_at, row.id), reverse=True)
            native = debugging_default((row.model_dump() for row in prefix), case.decision_at)
            predictions = {"native": native["mode"] if native else None}
            if predict:
                predictions["hindsight"] = predict(list(reversed(prefix)), question=case.request,
                                                   before=case.decision_at)
            previous = {row.mode for row in prefix if row.scope != "once"}
            for name, mode in predictions.items():
                score = individual[name]
                score["eligible"] += 1
                score["matched"] += mode == case.expected
                score["repeat_matched"] += mode == case.expected and mode in previous
                score["wrong_help"] += mode in {"hint", "example"} and mode != case.expected
                score["missed_help"] += mode in {None, "wait"} and case.expected != "wait"
                score["abstained"] += mode is None
        for name, counts in individual.items():
            scores[name].update(counts)
        if predict:
            by_learner[group.learner] = {
                metric + "_delta": individual["hindsight"][metric] - individual["native"][metric]
                for metric in ("repeat_matched", "wrong_help")
            }
    return {"origin": dataset.origin, "learners": len(dataset.learners), **scores,
            **({"per_learner": by_learner} if predict else {"hindsight": "not_run"})}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--local-hindsight", action="store_true",
                        help="Compare with an isolated Hindsight configured for local inference")
    parser.add_argument("--port", type=int, default=8888)
    args = parser.parse_args()
    dataset = Dataset.model_validate_json(args.dataset.read_bytes())
    if args.local_hindsight:
        with httpx.Client(base_url=f"http://127.0.0.1:{args.port}", trust_env=False,
                          timeout=120) as client:
            def predict(rows, **kwargs):
                return local_prediction(client, rows, **kwargs)
            result = measure(dataset, predict)
    else:
        result = measure(dataset)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
