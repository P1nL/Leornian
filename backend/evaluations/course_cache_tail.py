"""Measure the visible text after the first token mismatch, not provider cache internals."""

import argparse
import json
import os
from collections import Counter
from os.path import commonprefix
from pathlib import Path
from urllib.parse import urlsplit

from leornian.agent_runtime.context_compaction import CONTEXT_PREFIX, encode
from leornian.agent_runtime.course_prompt import SNAPSHOT_PREFIX, index_history_fields
from leornian.platform.database import Database

MISSING = object()


def strings(value):
    if isinstance(value, (list, dict)):
        for item in (value.values() if isinstance(value, dict) else value):
            yield from strings(item)
    elif isinstance(value, str):
        yield value
        nested = value.removeprefix(CONTEXT_PREFIX).removeprefix(SNAPSHOT_PREFIX)
        if nested.startswith(("{", "[")):
            try:
                yield from strings(json.loads(nested))
            except ValueError:
                pass


def spans(value, previous, start, path=()):
    if previous is not MISSING and encode(value) == encode(previous):
        yield start, start + len(encode(value)), "same_field", None
    elif isinstance(value, dict):
        cursor = start + 1
        for key, item in value.items():
            cursor += len(encode(key)) + 1
            old = previous.get(key, MISSING) if isinstance(previous, dict) else MISSING
            yield from spans(item, old, cursor, (*path, key))
            cursor += len(encode(item)) + 1
    elif isinstance(value, list):
        cursor = start + 1
        older = previous if isinstance(previous, list) else []
        for index, item in enumerate(value):
            old = older[index] if index < len(older) else MISSING
            if isinstance(item, dict):
                identity = next((key for key in ("turn_id", "node_key") if key in item), None)
                if identity:
                    old = next((row for row in older if isinstance(row, dict)
                                and row.get(identity) == item[identity]), MISSING)
            yield from spans(item, old, cursor, (*path, index))
            cursor += len(encode(item)) + 1
    elif isinstance(value, str) and (path[-1] in {
        "tutor_excerpt", "learner_excerpt", "candidate", "resume_at",
    } or len(path) >= 2 and path[-2] == "learner_messages"):
        yield start, start + len(encode(value)), "content", value


def measure(tokenizer, prior, current, earlier, *, indexed):
    prefix = CONTEXT_PREFIX if current[2]["content"].startswith(CONTEXT_PREFIX) else ""
    pair = []
    for messages in (prior, current):
        text = messages[2]["content"]
        envelope = json.loads(text.removeprefix(prefix))
        snapshot = json.loads(messages[1]["content"].removeprefix(SNAPSHOT_PREFIX))
        if indexed:
            index_history_fields(snapshot, envelope.get("turn_evidence", envelope))
            text = prefix + encode(envelope)
        else:
            assert prefix + encode(envelope) == text
        pair.append((snapshot, envelope, tokenizer.encode(text, add_special_tokens=False)))
    (old_snapshot, before, old_tokens), (new_snapshot, after, tokens) = pair
    if prior[0] != current[0] or old_snapshot != new_snapshot:
        raise ValueError("A system or snapshot difference precedes the envelope.")
    first = len(commonprefix((old_tokens.ids, tokens.ids)))
    fields = []
    for start, end, category, value in spans(after, before, len(prefix)):
        if category == "content":
            category = "text_seen_elsewhere" if any(value in text for text in earlier) else "text"
        fields.append((start, end, category))
    counts = Counter()
    for start, end in tokens.offsets[first:]:
        counts[next((category for low, high, category in fields if low <= start and end <= high),
                    "metadata_or_framing")] += 1
    for message in current[3:]:
        text = message["content"]
        counts["text_seen_elsewhere" if any(text in old for old in earlier) else "text"] += len(
            tokenizer.encode(text, add_special_tokens=False).ids,
        )
    return {"visible_tail_tokens": counts.total(), "categories": dict(counts)}


def main():
    from tokenizers import Tokenizer

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--tokenizer", type=Path, required=True)
    args = parser.parse_args()
    url = os.environ["LEORNIAN_TEST_DATABASE_URL"]
    target = urlsplit(url)
    if target.hostname not in {"127.0.0.1", "localhost"} or target.path != "/leornian_test":
        parser.error("Only local leornian_test is accepted.")
    report = json.loads(args.source.read_text(encoding="utf-8"))
    turns = [turn for turn in report["turns"] if turn["arm"] == "new"]
    if [turn["round"] for turn in turns] != [1, 2, 3, 4]:
        parser.error("Expected four v5 source rounds.")
    tokenizer = Tokenizer.from_file(str(args.tokenizer))
    with Database(url).transaction() as conn:
        for phase, stages in (("author", {"author", "tool_followup", "author_repair"}),
                              ("review", {"review", "re_review", "review_format_repair"})):
            previous = None
            earlier = set()
            for turn in turns:
                for call in turn["calls"]:
                    if call["phase"] not in stages:
                        continue
                    row = conn.execute(
                        "SELECT request FROM runtime.external_calls WHERE id=%s AND run_id=%s "
                        "AND context_manifest->>'course_prompt_layout'='course-history.v5'",
                        (call["call_id"], turn["run"]),
                    ).fetchone()
                    messages = row["request"]["messages"]
                    if turn["round"] == 4 and call["phase"] == phase:
                        if row["request"].get("tools") != previous.get("tools"):
                            raise ValueError("Tool definitions changed before the envelope.")
                        result = {name: measure(tokenizer, previous["messages"], messages, earlier,
                                                indexed=indexed)
                                  for name, indexed in (("v5", False), ("v6", True))}
                        print(json.dumps({"phase": phase, "receipt": call["tokens"], **result}))
                        break
                    if call["phase"] == phase:
                        previous = row["request"]
                    earlier.update(strings(messages))


if __name__ == "__main__":
    main()
