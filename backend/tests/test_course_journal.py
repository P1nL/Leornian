import json
from copy import deepcopy

import pytest

from leornian.agent_runtime.context_compaction import CONTEXT_PREFIX, encode
from leornian.agent_runtime.context_usage import estimate_context
from leornian.agent_runtime.course_journal import apply_changes, journal_request
from leornian.agent_runtime.course_prompt import SNAPSHOT_PREFIX
from leornian.agent_runtime.policies import estimate_tokens


def message(content):
    return {"role": "user", "content": content}


def wire(family, turn, past=(), *, material="lesson", candidate="candidate", scope="conversation"):
    facts = {
        "origin": {"turn_id": turn, "kind": "learner_message", "started_at": "start-" + turn},
        "node": {"node_continuity": {"resume_at": past[-1] if past else "", "checked_topics": []}},
        "history": {"learner_stated": [], "dialogue": [
            {"turn_id": key, "learner_excerpt": "q-" + key, "tutor_excerpt": "a-" + key}
            for key in past
        ]}, "turn_scope": {"surface": scope},
    }
    extra = []
    if family == "author":
        envelope = CONTEXT_PREFIX + encode(facts)
        extra = [message("q-" + turn)]
    else:
        facts["learner_messages"] = ["q-" + turn]
        if family == "scope":
            facts["history"].pop("dialogue")
            facts["preceding_reply"] = ({"turn_id": past[-1], "text": "a-" + past[-1],
                "learner_message": {"text": "q-" + past[-1], "start": 0, "truncated": False},
            } if past else {"complete": True})
            envelope = encode({"turn": facts})
        else:
            envelope = encode({"turn_evidence": facts, "candidate_call_id": turn,
                               "required_checks": ["grounding"], "candidate": candidate})
    return {"model": "model", "messages": [
        {"role": "system", "content": "policy " + family}, message(SNAPSHOT_PREFIX + material),
        message(envelope), *extra,
    ]}


def record(packed, journal):
    return {"id": "prior", "messages": packed["messages"][:2+journal["frames"]],
            "options": {key: value for key, value in packed.items()
                        if key not in {"messages", "max_tokens"}}}


def resolved(packed, journal):
    states = packed["messages"][2:2+journal["frames"]]
    state = json.loads(states[0]["content"])["state"]
    for item in states[1:]:
        apply_changes(state, json.loads(item["content"])["updates"])
    remaining = packed["messages"][2+journal["frames"]:]
    if remaining and remaining[0]["role"] == "user":
        apply_changes(state, json.loads(remaining[0]["content"])["current_only"])
    return state


@pytest.mark.parametrize("family", ["scope", "author", "review"])
def test_scope_and_author_keep_full_first_input_review_excludes_its_old_candidate(family):
    first = wire(family, "one", candidate="never replay rejected or private candidate")
    second = wire(family, "two", ["one"], candidate="consider only this")
    saved = deepcopy(second)
    first_wire, info = journal_request(first, family, lambda *_: pytest.fail("cold lookup"))

    def lookup(key, role):
        assert (key, role) == ("one", family)
        return record(first_wire, info)

    packed, journal = journal_request(second, family, lookup)
    assert journal["action"] == "append" and journal["frames"] == 2 and second == saved
    preserved = len(first_wire["messages"]) - (family == "review")
    assert packed["messages"][:preserved] == first_wire["messages"][:preserved]
    assert "never replay" not in encode(packed)
    expected = json.loads(saved["messages"][2]["content"].removeprefix(CONTEXT_PREFIX))
    if family == "author":
        expected["learner_messages"] = [saved["messages"][3]["content"]]
    assert resolved(packed, journal) == expected


def test_scope_without_wire_ids_requires_both_trusted_turn_and_visible_question():
    first = wire("scope", "one")
    data = json.loads(first["messages"][2]["content"])
    data["turn"]["origin"] = {"kind": "learner_message"}
    first["messages"][2]["content"] = encode(data)
    packed, info = journal_request(first, "scope", lambda *_: None)
    second = wire("scope", "two", ["one"])
    for source, expected in (("one", "append"), ("other", "rebuild"), (None, "rebuild")):
        prior = {**record(packed, info), "turn_id": source}
        _, journal = journal_request(second, "scope", lambda *_, row=prior: row)
        assert journal["action"] == expected
    data["turn"]["learner_messages"] = ["different"]
    first["messages"][2]["content"] = encode(data)
    packed, info = journal_request(first, "scope", lambda *_: None)
    prior = {**record(packed, info), "turn_id": "one"}
    _, journal = journal_request(second, "scope", lambda *_: prior)
    assert journal["action"] == "rebuild"


@pytest.mark.parametrize("change", ["window", "shorter_quote", "permissions", "system", "tools"])
def test_rebuild_rechecks_every_retained_frame_not_only_the_last(change):
    first, info = journal_request(wire("author", "one"), "author", lambda *_: None)
    second, info2 = journal_request(wire("author", "two", ["one"]), "author",
                                    lambda *_: record(first, info))
    third = wire("author", "three", ["two"] if change == "window" else ["one", "two"])
    if change == "shorter_quote":
        data = json.loads(third["messages"][2]["content"].removeprefix(CONTEXT_PREFIX))
        data["history"]["dialogue"][0]["learner_excerpt"] = "q-"
        third["messages"][2]["content"] = CONTEXT_PREFIX + encode(data)
    elif change == "permissions":
        third["messages"][1] = message(SNAPSHOT_PREFIX + "replacement source")
    elif change == "system":
        third["messages"][0]["content"] += " changed"
    elif change == "tools":
        third["tools"] = [{"type": "function", "function": {"name": "other"}}]
    packed, rebuilt = journal_request(third, "author", lambda *_: record(second, info2))
    assert rebuilt["action"] == "rebuild" and rebuilt["frames"] == 1
    if change in {"window", "shorter_quote"}:
        assert "q-one" not in encode(packed)
    if change == "permissions":
        assert SNAPSHOT_PREFIX + "lesson" not in encode(packed)


def test_current_tool_pair_and_private_payload_never_become_journal_frames():
    original = wire("author", "first")
    facts = json.loads(original["messages"][2]["content"].removeprefix(CONTEXT_PREFIX))
    facts["tool_observations"] = ["private tool observation"]
    original["messages"][2]["content"] = CONTEXT_PREFIX + encode(facts)
    pair = [{"role": "assistant", "tool_calls": [{"id": "call"}], "reasoning_content": "private"},
            {"role": "tool", "tool_call_id": "call", "content": "private tool result"}]
    original["messages"].extend(pair)
    packed, info = journal_request(original, "tool_followup", lambda *_: None)
    assert packed["messages"][-2:] == pair
    assert "private" not in encode(record(packed, info))
    facts["learner_messages"] = ["q-first"]
    assert resolved(packed, info) == facts


def test_budget_drops_previous_frames_before_falling_back_to_existing_layout():
    previous = wire("author", "first")
    previous["messages"][3]["content"] = "large " * 110
    packed, info = journal_request(previous, "author", lambda *_: None)
    current = wire("author", "second", ["first"])
    facts = json.loads(current["messages"][2]["content"].removeprefix(CONTEXT_PREFIX))
    facts["history"]["dialogue"][0]["learner_excerpt"] = previous["messages"][3]["content"]
    current["messages"][2]["content"] = CONTEXT_PREFIX + encode(facts)
    fresh, _ = journal_request(current, "author", lambda *_: None)
    def lookup(*_):
        return record(packed, info)

    rebuilt, status = journal_request(current, "author", lookup,
                                      {"input_limit": estimate_tokens(fresh)})
    assert rebuilt == fresh and status["action"] == "rebuild_budget"
    assert journal_request(current, "author", lookup, {"input_limit": 1}) == (current, None)


def test_usage_counts_the_previous_question_as_history_and_only_the_new_question_as_current():
    first, info = journal_request(wire("author", "first"), "author", lambda *_: None)
    second, journal = journal_request(wire("author", "next", ["first"]), "author",
                                      lambda *_: record(first, info))
    measured = estimate_context(second, "tutor.v1", journal_frames=journal["frames"])
    assert measured.current_input == estimate_tokens(["q-next"])
    assert measured.history >= estimate_tokens(["q-first"])


def test_current_learner_clarification_is_preserved_and_host_repair_stays_separate():
    original = wire("author", "first")
    repair = message('{"issues":["repair only the candidate"]}')
    original["messages"].extend([message("a learner clarification"), repair])
    packed, info = journal_request(original, "author_repair", lambda *_: None, learner_inputs=2)
    frame = json.loads(packed["messages"][2]["content"])["state"]
    assert frame["learner_messages"] == ["q-first", "a learner clarification"]
    assert packed["messages"][-1] == repair and info["frames"] == 1
    fresh, info2 = journal_request(wire("author", "next", ["first"]), "author",
                                   lambda *_: record(packed, info))
    assert info2["action"] == "rebuild" and "a learner clarification" not in encode(fresh)
