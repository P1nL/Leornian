"""Compare the same offline Tutor with prior actions or a Hindsight bank summary."""

import argparse
import json
import random
import sys
import time
from pathlib import Path
from typing import Literal
from uuid import uuid4

import httpx
from pydantic import AwareDatetime, Field, model_validator

from evaluations.debug_help import Key
from leornian.modules.tutor.teaching_guidance import INTERACTIVE_TEACHING_POLICY
from leornian.shared_kernel.contracts import Contract

Action = Literal["hint", "example", "wait", "recap", "resume", "ask"]
Scene = Literal["debugging", "resuming"]
ACTIONS = {"debugging": {"hint", "example", "wait"}, "resuming": {"recap", "resume"}}
MODEL_ID = "teaching-preferences"
TEMPLATE = Path(__file__).with_name("teaching_memory_bank.json")


class ActionEvent(Contract):
    id: Key
    lesson: Key
    scene: Scene
    at: AwareDatetime
    available_at: AwareDatetime
    situation: Key
    offered: list[Action]
    selected: Action
    source: Literal["learner", "temporary", "system"]
    learner_words: Key | None = None

    @model_validator(mode="after")
    def meaningful_options(self):
        if self.at > self.available_at or self.selected not in self.offered:
            raise ValueError("An event must report an available choice and its availability time.")
        if not set(self.offered) <= ACTIONS[self.scene]:
            raise ValueError("An option does not apply to this scene.")
        if self.source in {"learner", "temporary"} and len(set(self.offered)) < 2:
            raise ValueError("An active choice requires real alternatives.")
        if self.source == "system" and self.learner_words:
            raise ValueError("A system event cannot be attributed to the learner.")
        return self


class Probe(Contract):
    id: Key
    lesson: Key
    scene: Scene
    decision_at: AwareDatetime
    situation: Key
    request: Key
    later_choice: ActionEvent

    @model_validator(mode="after")
    def held_out(self):
        choice = self.later_choice
        if (choice.lesson != self.lesson or choice.scene != self.scene
                or choice.at <= self.decision_at or not choice.learner_words):
            raise ValueError("The outcome must be a later learner expression in the target lesson.")
        return self


class Learner(Contract):
    learner: Key
    history: list[ActionEvent]
    probes: list[Probe] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_ids(self):
        for rows in (self.history, self.probes):
            if len({row.id for row in rows}) != len(rows):
                raise ValueError("Duplicate events or probes for this learner.")
        return self


class Dataset(Contract):
    origin: Literal["scripted_fixture", "approved_learner_export"]
    consent_ref: Key | None = None
    learners: list[Learner] = Field(min_length=1)

    @model_validator(mode="after")
    def provenance(self):
        if self.origin == "approved_learner_export" and not self.consent_ref:
            raise ValueError("A learner export requires a reference to the comparison permission.")
        if len({row.learner for row in self.learners}) != len(self.learners):
            raise ValueError("Use one history per learner.")
        return self


def history_at(history: list[ActionEvent], probe: Probe) -> str:
    observed = sorted(
        (row for row in history
         if row.lesson != probe.lesson and row.available_at < probe.decision_at),
        key=lambda row: (row.at, row.id),
    )
    return "\n".join(
        row.model_dump_json(exclude={"available_at"}, exclude_none=True) for row in observed
    )


def _operation(client, bank, operation_id, *, timeout=600):
    deadline = time.monotonic() + timeout
    while True:
        receipt = client.get(f"{bank}/operations/{operation_id}").raise_for_status().json()
        status = receipt["status"]
        if status == "completed":
            return
        if status not in {"pending", "processing"}:
            detail = receipt.get("error_message")
            raise RuntimeError(f"Operation {operation_id}: {status}: {detail}")
        if time.monotonic() >= deadline:
            raise RuntimeError(f"Operation {operation_id} remains {status}; inspect before retry.")
        time.sleep(2)


def bank_summary(client, template, history):
    if not history:
        return ""
    bank_id = f"leornian-memory-eval-{uuid4().hex}"
    bank = f"/v1/default/banks/{bank_id}"
    stage = "configure"
    try:
        # One explicit consolidation per snapshot gives both arms a fixed historical cutoff.
        settings = {**template["bank"], "enable_auto_consolidation": False}
        client.post(f"{bank}/import", json={"version": "1", "bank": settings}).raise_for_status()
        stage = "retain"
        payload = {"async": False, "items": [{
            "document_id": "history",
            "content": history,
            "context": "Dated teaching events. Each line is one event, not a standing preference.",
        }]}
        saved = client.post(f"{bank}/memories", json=payload).raise_for_status().json()
        if (saved.get("success") is not True or saved.get("bank_id") != bank_id
                or saved.get("items_count") != 1 or saved.get("async") is not False):
            raise ValueError("No completed retain receipt.")
        stage = "consolidate"
        merged = client.post(f"{bank}/consolidate", json={}).raise_for_status().json()
        _operation(client, bank, merged["operation_id"])
        stage = "generate teaching-preferences"
        imported = client.post(
            f"{bank}/import",
            json={"version": "1", "mental_models": template["mental_models"]},
        ).raise_for_status().json()
        operation_ids = imported["operation_ids"]
        if len(operation_ids) != 1:
            raise ValueError("Expected one summary generation receipt.")
        _operation(client, bank, operation_ids[0])
        stage = "read teaching-preferences"
        profile = client.get(f"{bank}/mental-models/{MODEL_ID}").raise_for_status().json()
        content = profile["content"]
        if not isinstance(content, str) or not content.strip() or not profile["last_refreshed_at"]:
            raise ValueError("No completed refresh with stored summary content.")
        stage = "remove completed experiment bank"
        client.delete(bank).raise_for_status()
        return content
    except (httpx.HTTPError, KeyError, ValueError, RuntimeError) as error:
        raise RuntimeError(f"Hindsight {stage}; inspect {bank_id}: {error}") from error


def tutoring_reply(client, model, probe, memory, *, api="ollama"):
    system = INTERACTIVE_TEACHING_POLICY + (
        "This is one Tutor turn. Honor the learner's current request and current state first. "
        "Use history only as conditional evidence when the current request leaves a choice open. "
        "If supplied, history describes learning events or summarizes those events. "
        "Repeated active choices with genuine alternatives can suggest a habit even without "
        "a future instruction; a system default or a temporary exception cannot. "
        "Do not presume a preference when evidence is weak. "
        "Reply directly to the learner in Chinese."
    )
    prompt = json.dumps({
        "scene": probe.scene, "situation": probe.situation, "request": probe.request,
        "prior_context": memory,
    }, ensure_ascii=False)
    request = {
        "model": model,
        "stream": False,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
    }
    if api == "chat-completions":
        reply = client.post(
            "/v1/chat/completions",
            json={**request, "temperature": 0, "seed": 14, "max_tokens": 512},
        ).raise_for_status().json()
        answer = reply["choices"][0]
        finish, tokens = answer["finish_reason"], reply["usage"]["prompt_tokens"]
    else:
        options = {"temperature": 0, "seed": 14, "num_ctx": 8192, "num_predict": 512}
        answer = client.post(
            "/api/chat", json={**request, "options": options},
        ).raise_for_status().json()
        finish, tokens = answer["done_reason"], answer["prompt_eval_count"]
    if finish != "stop":
        raise RuntimeError(f"Tutor reply did not finish: {finish}")
    text = answer["message"]["content"].strip()
    if not text:
        raise ValueError("Tutor reply was empty.")
    return {"text": text, "input_tokens": tokens}


def compare(dataset, summarize, respond):
    rows = []
    for learner in dataset.learners:
        snapshots = {}
        for probe in learner.probes:
            print(f"Comparing {learner.learner}/{probe.id}", file=sys.stderr, flush=True)
            history = history_at(learner.history, probe)
            if history not in snapshots:
                started = time.monotonic()
                try:
                    snapshots[history] = {
                        "summary": summarize(history),
                        "seconds": round(time.monotonic() - started, 2),
                    }
                except RuntimeError as error:
                    snapshots[history] = {"error": str(error)}
            snapshot = snapshots[history]
            options = {"history": history}
            if "summary" in snapshot:
                options["hindsight"] = snapshot["summary"]
            # Balance which arm generates first; no generated reply enters the other arm.
            if len(rows) % 2:
                options = dict(reversed(list(options.items())))
            answers = {}
            for arm, text in options.items():
                try:
                    answers[arm] = respond(probe, text)
                except (httpx.HTTPError, KeyError, ValueError, RuntimeError) as error:
                    answers[arm] = {"error": str(error)}
            row = {
                "learner": learner.learner, "probe": probe.id, "scene": probe.scene,
                "situation": probe.situation, "request": probe.request,
                "later_choice": probe.later_choice.selected,
                "later_expression": probe.later_choice.learner_words,
                "memory": snapshot, "answers": answers,
            }
            rows.append(row)
            for error in [snapshot.get("error"), *(a.get("error") for a in answers.values())]:
                if error:
                    print(error, file=sys.stderr, flush=True)
    return rows


def blind(rows):
    rng = random.Random()
    for index, row in enumerate(rows, start=1):
        if len(row["answers"]) != 2 or any("error" in a for a in row["answers"].values()):
            continue
        arms = list(row["answers"])
        rng.shuffle(arms)
        yield {
            "case": index, "request": row["request"], "situation": row["situation"],
            "later_choice": row["later_choice"], "later_expression": row["later_expression"],
            **{label: row["answers"][arm]["text"]
               for label, arm in zip(("A", "B"), arms, strict=True)},
        }, dict(zip(("A", "B"), arms, strict=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--hindsight-port", type=int, default=18888)
    parser.add_argument("--tutor-port", type=int, default=18134)
    parser.add_argument("--tutor-api", choices=("ollama", "chat-completions"), default="ollama")
    parser.add_argument("--model", default="qwen3:4b-instruct-2507-q4_K_M")
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--blind", type=Path, required=True)
    args = parser.parse_args()
    dataset = Dataset.model_validate_json(args.dataset.read_bytes())
    template = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{args.hindsight_port}", trust_env=False,
                     timeout=600) as hindsight,
        httpx.Client(base_url=f"http://127.0.0.1:{args.tutor_port}", trust_env=False,
                     timeout=180) as tutor,
    ):
        rows = compare(
            dataset, lambda rows: bank_summary(hindsight, template, rows),
            lambda probe, memory: tutoring_reply(tutor, args.model, probe, memory,
                                                 api=args.tutor_api),
        )
    pairs = list(blind(rows))
    blinded = [row for row, _ in pairs]
    key = {row["case"]: labels for row, labels in pairs}
    report = {
        "origin": dataset.origin, "tutor_model": args.model, "tutor_api": args.tutor_api,
        "cases": rows, "blind_key": key,
    }
    args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    args.blind.write_text(json.dumps(blinded, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Completed pairs: {len(pairs)}/{len(rows)}", file=sys.stderr)
    if len(pairs) != len(rows):
        sys.exit(1)


if __name__ == "__main__":
    main()
