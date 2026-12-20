"""Replay frozen v7 inputs; measure visible text, never predict provider cache hits."""

import argparse
import json
import os
from copy import deepcopy
from os.path import commonprefix
from pathlib import Path
from urllib.parse import urlsplit

from leornian.agent_runtime.context_compaction import COURSE_PREVIEW_CHARS, encode
from leornian.agent_runtime.course_journal import REVIEW_FIELDS, apply_changes
from leornian.agent_runtime.usage_view import receipt_tokens
from leornian.platform.database import Database


def stable_head(messages, family):
    state = None
    for message in messages[2:]:
        record = json.loads(message["content"])
        if "state" in record:
            state = deepcopy(record["state"])
        elif "updates" in record:
            apply_changes(state, record["updates"])
        else:
            break
    facts = state["turn_evidence"] if family == "review" else state
    history = facts["history"]
    head = [entry["content"] for entry in messages[:2]]
    if family == "review":
        head.append(encode({key: value for key, value in state.items() if key in REVIEW_FIELDS}))
    for index, item in enumerate(history["dialogue"]):
        suffix = history.get("dialogue_suffixes", {}).get(str(index), {})
        public = {key: item[key] for key in ("turn_id", "offset") if key in item}
        for field, width in (("tutor_excerpt", COURSE_PREVIEW_CHARS), ("learner_excerpt", 400)):
            if field in item:
                public[field] = (item[field] + suffix.get(field, ""))[:width]
        head.append(encode(public))
    return head


def prefix_size(tokenize, before, after):
    matched = 0
    for left, right in zip(before, after, strict=False):
        first, second = tokenize(left), tokenize(right)
        matched += len(commonprefix((first, second)))
        if left != right:
            break
    return matched


def repeated_tokens(tokens, previous, width=32):
    covered = set()
    for index in range(len(tokens) - width + 1):
        if tuple(tokens[index:index + width]) in previous:
            covered.update(range(index, index + width))
    return len(covered)


def replay(conn, report, tokenize):
    prior = set()
    cold = {}
    rounds = {}
    for turn in report["turns"]:
        if turn["arm"] != "new" or turn["round"] not in {1, 3, 4}:
            continue
        for entry in turn["calls"]:
            phase = entry["phase"]
            if turn["round"] != 1 and phase not in {"author", "review"}:
                continue
            row = conn.execute(
                "SELECT request,response_body FROM runtime.external_calls WHERE id=%s AND run_id=%s"
                " AND context_manifest->>'course_prompt_layout'='role-journal.v7'",
                (entry["call_id"], turn["run"]),
            ).fetchone()
            request = row["request"]
            usage = receipt_tokens(json.loads(row["response_body"])["usage"])
            if any(usage[key] != entry["tokens"][key] for key in ("input", "cached_input")):
                raise ValueError("Stored receipt differs from the report.")
            if turn["round"] == 1:
                pieces = [("system" if msg["role"] == "system" else "evidence", msg["content"])
                          for msg in request["messages"]]
                if request.get("tools"):
                    pieces.append(("tools", encode(request["tools"])))
                current, repeated = [], {}
                for section, text in pieces:
                    tokens = tokenize(text)
                    repeated[section] = repeated.get(section, 0) + repeated_tokens(tokens, prior)
                    current.append(tokens)
                cold[phase] = {"input": usage["input"], "read": usage["cached_input"],
                               "repeated_visible": repeated}
                for tokens in current:
                    prior.update(tuple(tokens[index:index + 32]) for index in range(len(tokens)-31))
            else:
                rounds[turn["round"], phase] = request
    window = {}
    for phase in ("author", "review"):
        old, new = rounds[3, phase], rounds[4, phase]
        if old.get("tools") != new.get("tools"):
            raise ValueError("Tool definitions changed.")
        before, after = old["messages"], new["messages"]
        old_head, new_head = stable_head(before, phase), stable_head(after, phase)
        window[phase] = {
            "v7_visible_prefix": prefix_size(tokenize, [msg["content"] for msg in before],
                                             [msg["content"] for msg in after]),
            "split_visible_prefix": prefix_size(tokenize, old_head, new_head),
            "intact_public_entries": len(commonprefix((old_head[2 + (phase == "review"):],
                                                      new_head[2 + (phase == "review"):]))),
        }
    return {"first": cold, "fourth": window}


def main():
    from tokenizers import Tokenizer

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, nargs="+")
    parser.add_argument("--tokenizer", type=Path, required=True)
    args = parser.parse_args()
    url = os.environ["LEORNIAN_TEST_DATABASE_URL"]
    target = urlsplit(url)
    if target.hostname not in {"127.0.0.1", "localhost"} or target.path != "/leornian_test":
        parser.error("Only local leornian_test is accepted.")
    tokenizer = Tokenizer.from_file(str(args.tokenizer))
    with Database(url).transaction(snapshot=True) as conn:
        for path in args.reports:
            result = replay(conn, json.loads(path.read_text(encoding="utf-8")),
                            lambda text: tokenizer.encode(text, add_special_tokens=False).ids)
            print(path.name, json.dumps(result))


if __name__ == "__main__":
    main()
