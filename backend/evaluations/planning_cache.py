"""Compare frozen planning messages without printing learner or source text."""

import argparse
import json
import sys
from collections import Counter, defaultdict
from os.path import commonprefix
from pathlib import Path

from leornian.agent_runtime.usage_view import receipt_tokens
from leornian.vendor.deeptutor.model_wire import chat_payload


def boundary(previous, messages):
    if previous is None:
        return "-"
    for index, (before, after) in enumerate(zip(previous, messages, strict=False), 1):
        if before == after:
            continue
        if before["role"] != after["role"]:
            return f"{index}:role"
        left, right = before["content"], after["content"]
        if left == right:
            return f"{index}:metadata"
        return f"{index}:{len(commonprefix((left, right))) + 1}"
    return "=" if len(previous) == len(messages) else f"{min(len(previous), len(messages)) + 1}:1"


def report(rows):
    previous = None
    stages = {}
    totals = [0, 0, 0]
    repeated = [0, 0, 0]
    print("step stage input hit miss output previous same_stage")
    for row in rows:
        stage, messages = row["stage"], row["messages"]
        usage = receipt_tokens(row["usage"])
        counts = [usage[key] for key in ("input", "cached_input", "output")]
        prompt, hit, output = counts
        print(row["step"], stage, prompt, hit, prompt - hit, output,
              boundary(previous, messages), boundary(stages.get(stage), messages))
        for index, count in enumerate(counts):
            totals[index] += count
            if stage in stages:
                repeated[index] += count
        previous = stages[stage] = messages
    for label, (prompt, hit, output) in (("all", totals), ("same_stage", repeated)):
        if prompt:
            print(label, prompt, hit, prompt - hit, output, f"{hit / prompt:.2%}")


def wire_parts(request, tokenize):
    protocol = request.get("_wire_protocol", "chat_completions.v1").removesuffix(".v1")
    if (request.get("tools") or any(set(message) != {"role", "content"}
                   or message["role"] not in {"system", "user", "assistant"}
                   or not isinstance(message["content"], str) for message in request["messages"])):
        raise ValueError("Expected text-only planning requests without tools.")
    wire = chat_payload(protocol, request)
    if "messages" in wire:
        parts = []
        if wire.get("system"):
            parts.append(("instructions", wire["system"]))
        parts.extend((item["role"], item["content"]) for item in wire["messages"])
        text = []
        for role, value in parts:
            if isinstance(value, str):
                text.append((role, tokenize(value)))
            else:
                text.extend((role, tokenize(block["text"])) for block in value)
        return text
    parts = [("instructions", tokenize(wire["instructions"]))]
    for item in wire["input"]:
        text = item["content"][0]["text"] if item["role"] == "user" else item["content"]
        parts.append((item["role"], tokenize(text)))
    return parts


def prefix_tokens(before, after):
    matched = 0
    for (role, previous), (current_role, current) in zip(before, after, strict=False):
        if role != current_role:
            break
        if previous != current:
            return matched + len(commonprefix((previous, current)))
        matched += len(current)
    return matched


def measure(rows, tokenize):
    from evaluations.course_cache_visibility import repeated_tokens

    previous = []
    windows = set()
    authors = {}
    model = None
    for row in rows:
        request = row["request"]
        parts = wire_parts(request, tokenize)
        if model is not None and request["model"] != model:
            raise ValueError("Do not mix models in one replay.")
        model = request["model"]
        if row["sample"]:
            usage = receipt_tokens(row["usage"])
            prompt, hit = usage["input"], usage["cached_input"]
            matches = [(prior, prefix_tokens(before, parts)) for prior, before in previous]
            prefix = max((size for _, size in matches), default=0)
            other = max((size for prior, size in matches if prior["topic"] != row["topic"]),
                        default=0)
            same = max((size for prior, size in matches if prior["course"] == row["course"]),
                       default=0)
            seen = repeated = 0
            for _, tokens in parts:
                repeated += repeated_tokens(tokens[max(0, prefix - seen):], windows)
                seen += len(tokens)
            stats = Counter(calls=1, prompt=prompt, hit=hit, visible=seen, same=same,
                            other=other, prefix=prefix, gap=max(0, prefix - hit),
                            over=max(0, hit - prefix), repeated=repeated,
                            unmatched=seen - prefix - repeated)
            if row["stage"] == "delivery_review.v1":
                author = authors[row["run"]]
                shared = 0
                for left, right in zip(author[1:], parts[1:-1], strict=False):
                    if left != right:
                        break
                    shared += len(right[1])
                overlap = max(0, max(prefix, hit) - len(parts[0][1]))
                stats.update(shared=shared, blocked=max(0, shared - overlap),
                             review_tail=len(parts[-1][1]))
            yield row, stats
        if row["stage"] == "planner.v1":
            authors[row["run"]] = parts
        previous.append((row, parts))
        for _, tokens in parts:
            windows.update(tuple(tokens[index:index + 32]) for index in range(len(tokens) - 31))


def replay(rows, path):
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(path))
    totals = defaultdict(Counter)

    def tokenize(text):
        return tokenizer.encode(text, add_special_tokens=False).ids

    for row, stats in measure(rows, tokenize):
        phase = "route" if row["planning_requested"] else "discussion"
        stage = row["stage"] if row["stage"] == "material_check.v1" else f"{phase}:{row['stage']}"
        for key in ("all", row["topic"], stage):
            totals[key].update(stats)
    for key, stats in totals.items():
        print(key, json.dumps(dict(stats)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tokenizer", type=Path, help="Replay one chronological Responses sample.")
    args = parser.parse_args()
    rows = (json.loads(line) for line in sys.stdin if line.strip())
    if args.tokenizer:
        replay(rows, args.tokenizer)
    else:
        report(rows)
