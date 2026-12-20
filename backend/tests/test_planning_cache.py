import json
from types import SimpleNamespace

import pytest

from evaluations.planning_cache import measure, prefix_tokens, wire_parts
from evaluations.planning_cache_probe import messages_for, run
from leornian.bootstrap.route_discussion import share_evidence_window
from leornian.vendor.deeptutor.model_wire import chat_payload


def request(messages):
    return {"model": "deepseek-flash", "_wire_protocol": "openai_responses.v1",
            "messages": messages, "stream": True, "max_tokens": 192}


def test_responses_collects_private_instructions_even_after_evidence_swap():
    ordered, _ = messages_for("long-role", "course", 0, [])
    role = SimpleNamespace(messages=[ordered[index] for index in (0, 2, 1, 3)])
    before = chat_payload("openai_responses", request(role.messages))
    manifest = {}
    share_evidence_window(role, {"bound_materials": [ordered[1]["content"]]}, manifest)
    assert manifest["shared_evidence_window"] and role.messages == ordered
    assert chat_payload("openai_responses", request(role.messages)) == before
    review, _ = messages_for("long-role", "course", 1, [])
    assert wire_parts(request(review), list)[0] != wire_parts(request(ordered), list)[0]
    assert ordered[2]["content"] not in str(review)


def test_prefix_stops_at_changed_boundary_or_role():
    initial, _ = messages_for("split", "course", 0, [])
    split, _ = messages_for("split", "course", 1, [])
    assert initial[1]["content"] == split[1]["content"] + split[2]["content"]
    before = wire_parts(request(initial), list)
    after = wire_parts(request(split), list)
    assert prefix_tokens(before, after) == len(before[0][1]) + len(after[1][1])
    assert prefix_tokens(before, [before[0], ("assistant", before[1][1])]) == len(before[0][1])


def test_replay_separates_prior_prefix_from_repeated_evidence_and_review_tail():
    def row(stage, instruction, sample):
        messages = [{"role": "system", "content": instruction},
                    {"role": "user", "content": "教材" * 24}]
        if sample:
            messages.append({"role": "user", "content": "待审稿"})
        return {"stage": stage, "run": "one", "course": "one", "topic": "one",
                "sample": sample, "request": request(messages),
                "usage": {"input_tokens": 60, "input_tokens_details": {"cached_tokens": 1}}}

    rows = [row("planner.v1", "公共规划", False), row("delivery_review.v1", "公共审核", True)]
    [(_, stats)] = measure(rows, list)
    assert stats["prefix"] == stats["same"] == 2
    assert stats["gap"] == 1 and stats["other"] == 0
    assert stats["repeated"] == stats["blocked"] == stats["shared"] == 48
    assert stats["review_tail"] == 3 and stats["unmatched"] == 5


def test_probe_stops_on_unknown_without_saving_prompt(tmp_path):
    class UnknownGateway:
        settings = SimpleNamespace(model_name="deepseek-flash", model_protocol="openai_responses")
        endpoint = "unused"

        def request(self, messages, **options):
            return request(messages)

        def check_destination(self, endpoint, wire):
            return wire

        def send(self, endpoint, wire):
            raise TimeoutError

    path = tmp_path / "probe.json"
    with pytest.raises(TimeoutError):
        run(UnknownGateway(), path)
    [entry] = json.loads(path.read_text(encoding="utf-8"))["calls"]
    assert entry["status"] == "unknown" and "messages" not in entry
