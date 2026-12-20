"""Compare append-only input with a changed tail. No probe response enters teaching."""

import argparse
import json
import os
import time
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from leornian.agent_runtime.gateway import ChatCompletionsGateway
from leornian.agent_runtime.usage_view import receipt_tokens
from leornian.platform.config import Settings
from leornian.platform.database import Database


def probe_request(source, evidence, label, *, changed, count):
    system, snapshot, _ = source["messages"]
    messages = [{**system, "content": label + "\n" + system["content"]}, snapshot]
    for index, message in enumerate(evidence[:count]):
        if index:
            messages.append({"role": "assistant", "content": "已收到。"})
        marker = "ABC"[count - 1] if changed and not index else "A"
        messages.append({**message, "content": marker + "\n" + message["content"]})
    return {**source, "messages": messages, "max_tokens": 64}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Previously recorded synthetic teaching report.")
    parser.add_argument("--live", action="store_true", required=True)
    args = parser.parse_args()
    report = json.loads(args.source.read_text(encoding="utf-8"))
    turns = [turn for turn in report["turns"] if turn["arm"] == "new"][:3]
    if [turn["round"] for turn in turns] != [1, 2, 3]:
        parser.error("Three consecutive source rounds are required.")
    url = os.environ["LEORNIAN_TEST_DATABASE_URL"]
    dest = urlsplit(url)
    if dest.hostname not in {"127.0.0.1", "localhost"} or dest.path != "/leornian_test":
        parser.error("Only local leornian_test is accepted.")
    gateway = ChatCompletionsGateway(Settings(
        database_url=url, model_name=report["model"], model_configuration_mode="development",
    ))
    gateway.require_ready()
    sources = []
    ids = [next(call["call_id"] for call in turn["calls"] if call["phase"] == "scope")
           for turn in turns]
    with Database(url).transaction() as conn:
        for identifier in ids:
            row = conn.execute(
                "SELECT c.request,c.endpoint FROM runtime.external_calls c "
                "JOIN runtime.runs r ON r.id=c.run_id JOIN identity.learners l ON l.id=r.actor_id "
                "WHERE c.id=%s AND l.display_name='Synthetic validation learner' "
                "AND c.status='result_recorded' AND c.context_manifest->>'course_phase'='scope'",
                (identifier,),
            ).fetchone()
            if not row or row["endpoint"] != gateway.endpoint:
                parser.error("Source must be a synthetic call to the configured endpoint.")
            sources.append(row["request"])
    source = sources[0]
    if not all(wire["model"] == report["model"] and not wire.get("tools")
               and len(wire["messages"]) == 3 and wire["messages"][:2] == source["messages"][:2]
               for wire in sources):
        parser.error("Expected the same role, snapshot, model and empty tools in all three rounds.")
    evidence = [wire["messages"][2] for wire in sources]
    labels = {arm: uuid4().hex for arm in ("append", "change")}
    result = {"mode": "boundary_probe", "model": report["model"], "source_calls": ids,
              "labels": labels, "interval_seconds": 8, "calls": []}
    path = args.source.with_name(f"boundary-{uuid4().hex[:12]}.json")

    def persist():
        path.write_text(json.dumps(result, indent=2), encoding="utf-8")

    print("REPORT", path.name, flush=True)
    for arm, label in labels.items():
        for count in (1, 2, 3):
            if count > 1:
                time.sleep(result["interval_seconds"])
            wire = probe_request(source, evidence, label, changed=arm == "change", count=count)
            entry = {"arm": arm, "round": count, "status": "dispatching"}
            result["calls"].append(entry)
            persist()
            try:
                receipt = gateway.send(gateway.endpoint, wire)
            except Exception:
                entry["status"] = "unknown"
                persist()
                raise
            entry.update(http=receipt.http_status, request_id=receipt.provider_request_id,
                         status="result_recorded" if receipt.http_status == 200 else "failed_known")
            persist()
            if receipt.http_status != 200:
                return 2
            body = json.loads(receipt.body)
            tokens = receipt_tokens(body.get("usage"))
            entry.update(completion_id=body.get("id"), tokens=tokens, usage=body.get("usage"))
            persist()
            if (not {"input", "cached_input", "uncached_input"} <= tokens.keys()
                    or tokens["input"] != tokens["cached_input"] + tokens["uncached_input"]):
                return 2
            print(arm, count, tokens["cached_input"], "/", tokens["input"], flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
