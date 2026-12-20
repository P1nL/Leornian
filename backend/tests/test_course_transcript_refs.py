import json
from copy import deepcopy

import pytest
from test_teaching_delivery import course_payload

from leornian.agent_runtime.context_compaction import CONTEXT_PREFIX, encode
from leornian.agent_runtime.course_prompt import (
    SNAPSHOT_PREFIX,
    PublishedHistoryPrefix,
    _refer_to_transcript,
)


def record(index):
    return {
        "turn_id": f"00000000-0000-0000-0000-{index:012d}",
        "completed_at": f"2026-12-11T10:00:0{index}+00:00",
        "focus": {
            "kind": "node", "plan_id": "11111111-1111-1111-1111-111111111111",
            "expected_plan_revision": 1, "node_key": "paths",
        },
        "learner_text": "我先查看文件，再解释路径。",
        "tutor_text": "先查看目录。\n再使用 Path.iterdir()。",
    }


def excerpt(text, start=0, end=None, **metadata):
    end = len(text) if end is None else end
    return {
        "text": text[start:end], "start": start, "end": end,
        "original_length": len(text), "truncated": start != 0 or end != len(text),
        **metadata,
    }


def test_event_changes_clear_old_state_and_keep_selection_indices_after_compaction():
    first, second, third = [record(index) for index in range(3)]
    node = {"key": "paths", "title": "Paths"}
    start = {"confirmed_node": node, "focus": first["focus"], "session": {"generation": 1},
             "material_demand": {"id": "earlier"}}
    changed = {**start, "session": {"generation": 2}}
    selection = {
        "node_key": "paths", "title": "Paths", "delivered_count": 3,
        "extracts": [{
            **{key: third[key] for key in ("turn_id", "completed_at", "focus")},
            "kind": "teaching", "excerpt": excerpt(third["tutor_text"]), "sources": [],
            "material_citations": [], "debug_help": None,
        }],
    }
    facts = {
        "node": {"focus": third["focus"], "confirmed_node": node},
        "materials": {}, "workspace": {"session": changed["session"]},
        "history": {"conversation_history": [first, second, third],
                    "delivered_teaching": [selection],
                    "teaching_events": {first["turn_id"]: start, third["turn_id"]: changed}},
    }
    for cut in (0, 1):
        boundary = {"through_turn_id": first["turn_id"], "completed_at": first["completed_at"],
                    "excerpts": False} if cut else None
        wire = PublishedHistoryPrefix(None, boundary=boundary)({"messages": [
            {"role": "system", "content": "Teach."},
            {"role": "user", "content": CONTEXT_PREFIX + encode(facts)},
        ]})
        snapshot = json.loads(wire["messages"][1]["content"].removeprefix(SNAPSHOT_PREFIX))
        events = snapshot["history"]["events"]
        assert events[0] == {"change": start}
        assert events[-3:] == [{"change": {"session": {"generation": 2}}}, third,
                               {"change": {"material_demand": None}}]
        tail = json.loads(wire["messages"][2]["content"].removeprefix(CONTEXT_PREFIX))
        assert tail["history"]["delivered_teaching"] == [[3, [2 - cut]]]
        restored = course_payload(wire)
        assert restored["materials"] == {}
        assert restored["workspace"] == facts["workspace"]
        assert restored["history"]["delivered_teaching"] == [selection]
        assert restored["history"]["conversation_history"] == [first, second, third][cut:]


@pytest.mark.parametrize("variant", ["full", "condition", "partial", "cut"])
def test_grouped_debug_extract_keeps_attribution_and_only_reuses_exact_messages(variant):
    first, second = record(1), record(2)
    node = {"key": "paths", "title": "Paths"}
    problem = {
        "turn_id": first["turn_id"], "condition_id": "saved" if variant == "condition" else None,
        "learner_message": excerpt(first["learner_text"], 0, 3 if variant == "partial" else None),
    }
    selection = {
        "node_key": "paths", "title": "Paths", "delivered_count": 2,
        "extracts": [{
            **{key: second[key] for key in ("turn_id", "completed_at", "focus")},
            "kind": "teaching", "excerpt": excerpt(second["tutor_text"], 2, 7),
            "sources": [{"source_id": "exact", "revision": 2}], "material_citations": [],
            "debug_help": {"mode": "hint"}, "debug_problem": problem,
        }],
    }
    facts = {
        "node": {"focus": second["focus"], "confirmed_node": node},
        "history": {"conversation_history": [first, second], "delivered_teaching": [selection],
                    "teaching_events": {first["turn_id"]: {"confirmed_node": node,
                                                          "focus": first["focus"]}}},
    }
    boundary = {"through_turn_id": first["turn_id"], "completed_at": first["completed_at"],
                "excerpts": False} if variant == "cut" else None
    wire = PublishedHistoryPrefix(None, boundary=boundary)({"messages": [
        {"role": "system", "content": "Review."},
        {"role": "user", "content": encode({"turn_evidence": facts, "candidate": "current"})},
    ]})
    tail = json.loads(wire["messages"][2]["content"])["turn_evidence"]
    count, extracts = tail["history"]["delivered_teaching"][0]
    assert count == 2
    assert extracts[0][1]["debug_problem"] == (0 if variant == "full" else problem)
    restored = course_payload(wire)["turn_evidence"]["history"]
    assert restored["delivered_teaching"] == [selection]


def round_trip(selection, records, *, short_selections=False):
    original = deepcopy(selection)
    _refer_to_transcript(selection, records, short_selections=short_selections)
    for envelope in (None, "turn_evidence"):
        facts = {
            "history": selection, "node": {"focus": {"node_key": "paths"}},
            "workspace": {"session": {"state": "ready"}},
        }
        data = {envelope: facts} if envelope else facts
        wire = {"messages": [
            {"role": "system", "content": ""},
            {"role": "user", "content": SNAPSHOT_PREFIX + encode({
                "node": {"goal": {"title": "Path course"}},
                "workspace": {"execution_environments": {"languages": []}},
                "history": {"conversation_history": records},
            })},
            {"role": "user", "content": ("" if envelope else CONTEXT_PREFIX) + encode(data)},
        ]}
        payload = course_payload(wire)
        restored = payload[envelope] if envelope else payload
        assert restored == {
            "history": {**original, "conversation_history": records},
            "node": {"focus": {"node_key": "paths"}, "goal": {"title": "Path course"}},
            "workspace": {
                "session": {"state": "ready"}, "execution_environments": {"languages": []},
            },
        }


def test_full_selection_refs_inherit_identity_and_preserve_delivery_metadata():
    records = [record(1), record(2)]
    current = records[1]
    selection = {
        "delivered_teaching": [{
            "node_key": "paths", "delivered_count": 2, "extracts": [{
                **{key: current[key] for key in ("turn_id", "completed_at", "focus")},
                "kind": "teaching", "sources": [], "material_citations": [],
                "debug_help": {"mode": "hint"}, "optional_metadata": None,
                "excerpt": excerpt(current["tutor_text"]),
            }],
        }],
        "learner_messages": [{
            "turn_id": current["turn_id"], "node_key": "paths",
            "kind": "learner_self_report", "excerpt": excerpt(current["learner_text"]),
        }],
    }
    round_trip(selection, records)
    assert selection["delivered_teaching"][0]["extracts"] == [{
        "conversation_index": 1, "kind": "teaching", "sources": [],
        "material_citations": [], "debug_help": {"mode": "hint"},
        "optional_metadata": None, "excerpt": {},
    }]
    assert selection["learner_messages"] == [{
        "conversation_index": 1, "kind": "learner_self_report", "excerpt": {},
    }]


def test_excerpt_refs_keep_slice_and_nondefault_metadata():
    current = record(1)
    selection = {"delivered_teaching": [{"extracts": [{
        "turn_id": current["turn_id"], "completed_at": "different timestamp",
        "focus": {**current["focus"], "node_key": "other"}, "kind": "teaching",
        "excerpt": excerpt(
            current["tutor_text"], 2, 8, original_length=900, truncated=False,
            exact_source=None,
        ),
    }]}]}
    round_trip(selection, [current])
    entry = selection["delivered_teaching"][0]["extracts"][0]
    assert entry["conversation_index"] == 0
    assert entry["completed_at"] == "different timestamp"
    assert entry["focus"]["node_key"] == "other"
    assert entry["excerpt"] == {
        "start": 2, "end": 8, "original_length": 900, "truncated": False,
        "exact_source": None,
    }


def test_reply_refs_share_index_and_use_existing_offset():
    current = record(1)
    selection = {
        "retained_quotes": [{
            "turn_id": current["turn_id"], "offset": 2,
            "tutor_excerpt": current["tutor_text"][2:8],
            "learner_excerpt": current["learner_text"][:5], "source": "retained",
        }],
        "prior_replies": [{
            "turn_id": current["turn_id"], "tutor_excerpt": current["tutor_text"],
            "learner_excerpt": "literal unmatched original",
        }],
    }
    round_trip(selection, [current])
    assert selection["retained_quotes"] == [{
        "conversation_index": 0, "offset": 2,
        "tutor_excerpt": {"end": 8}, "learner_excerpt": {"end": 5}, "source": "retained",
    }]
    assert selection["prior_replies"] == [{
        "conversation_index": 0, "tutor_excerpt": {},
        "learner_excerpt": "literal unmatched original",
    }]


@pytest.mark.parametrize("short_selections", [False, True])
def test_unavailable_mismatched_and_inconsistent_selections_stay_literal(short_selections):
    current = record(1)
    entries = [{
        **{key: current[key] for key in ("turn_id", "completed_at", "focus")},
        "excerpt": excerpt(current["tutor_text"]),
    }]
    entries.append({**deepcopy(entries[0]), "turn_id": record(2)["turn_id"]})
    entries.append({**deepcopy(entries[0]), "excerpt": excerpt("different published text")})
    entries.append({**deepcopy(entries[0]), "excerpt": excerpt(current["tutor_text"], end=5)})
    entries[-1]["excerpt"]["end"] += 1
    selection = {
        "delivered_teaching": [{"extracts": entries[1:]}],
        "prior_replies": [{
            "turn_id": record(2)["turn_id"], "tutor_excerpt": "compressed or unavailable",
        }],
        "learner_messages": [{
            "turn_id": current["turn_id"], "node_key": "paths",
            "excerpt": excerpt(current["learner_text"]),
        }],
    }
    original = deepcopy(selection)
    current["learner_text"] = None
    round_trip(selection, [current], short_selections=short_selections)
    assert selection == original


def test_short_default_selections_are_integer_indices():
    records = [record(1), record(2)]
    selection = {
        "delivered_teaching": [{"extracts": [{
            **{key: current[key] for key in ("turn_id", "completed_at", "focus")},
            "kind": "teaching", "sources": [], "material_citations": [],
            "excerpt": excerpt(current["tutor_text"]),
        } for current in records]}],
        "learner_messages": [{
            "turn_id": current["turn_id"], "node_key": current["focus"]["node_key"],
            "kind": "learner_self_report", "excerpt": excerpt(current["learner_text"]),
        } for current in records],
    }
    round_trip(selection, records, short_selections=True)
    assert selection["delivered_teaching"][0]["extracts"] == [0, 1]
    assert selection["learner_messages"] == [0, 1]


def test_short_overrides_restore_nondefault_sources_nulls_and_excerpt_properties():
    current = record(1)
    sources = [{"source_id": "22222222-2222-2222-2222-222222222222", "revision": 2}]
    selection = {
        "delivered_teaching": [{"extracts": [{
            **{key: current[key] for key in ("turn_id", "completed_at", "focus")},
            "kind": None, "sources": sources, "material_citations": None, "debug_help": None,
            "excerpt": excerpt(
                current["tutor_text"], 2, 8, original_length=900, truncated=False,
                exact_source=None,
            ),
        }]}],
        "learner_messages": [{
            "turn_id": current["turn_id"], "node_key": "different_node", "kind": None,
            "excerpt": excerpt(current["learner_text"], 1, 5, extra=None),
            "extra": None,
        }],
    }
    round_trip(selection, [current], short_selections=True)
    extract = selection["delivered_teaching"][0]["extracts"][0]
    assert extract == [0, {
        "kind": None, "sources": sources, "material_citations": None, "debug_help": None,
        "excerpt": {
            "start": 2, "end": 8, "original_length": 900, "truncated": False,
            "exact_source": None,
        },
    }]
    assert selection["learner_messages"] == [[0, {
        "node_key": "different_node", "kind": None,
        "excerpt": {"start": 1, "end": 5, "extra": None}, "extra": None,
    }]]


@pytest.mark.parametrize(("collection", "missing"), [
    ("extracts", "kind"), ("extracts", "excerpt"), ("extracts", "sources"),
    ("extracts", "material_citations"), ("learner_messages", "kind"),
    ("learner_messages", "excerpt"),
])
def test_short_rows_require_every_explicit_default_field(collection, missing):
    current = record(1)
    if collection == "extracts":
        entry = {
            **{key: current[key] for key in ("turn_id", "completed_at", "focus")},
            "kind": "teaching", "excerpt": excerpt(current["tutor_text"]),
            "sources": [], "material_citations": [],
        }
        selection = {"delivered_teaching": [{"extracts": [entry]}]}
    else:
        entry = {
            "turn_id": current["turn_id"], "node_key": "paths",
            "kind": "learner_self_report", "excerpt": excerpt(current["learner_text"]),
        }
        selection = {"learner_messages": [entry]}
    entry.pop(missing)
    round_trip(selection, [current], short_selections=True)
    packed = (
        selection["delivered_teaching"][0]["extracts"][0]
        if collection == "extracts" else selection["learner_messages"][0]
    )
    assert isinstance(packed, dict) and missing not in packed


@pytest.mark.parametrize("index", [None, -1, 1, True])
def test_missing_or_invalid_indices_keep_existing_reference_objects(index):
    entry = {"kind": "teaching", "excerpt": {}, "sources": [], "material_citations": []}
    if index is not None:
        entry["conversation_index"] = index
    selection = {"delivered_teaching": [{"extracts": [entry]}]}
    original = deepcopy(selection)
    _refer_to_transcript(selection, [record(1)], short_selections=True)
    assert selection == original


def test_mixed_short_and_object_rows_preserve_two_item_collection_boundaries():
    records = [record(1), record(2)]
    entries = [{
        **{key: current[key] for key in ("turn_id", "completed_at", "focus")},
        "kind": "teaching", "excerpt": excerpt(current["tutor_text"]),
        "sources": [], "material_citations": [],
    } for current in records]
    entries[1].pop("kind")
    selection = {"delivered_teaching": [{"extracts": entries}]}
    round_trip(selection, records, short_selections=True)
    packed = selection["delivered_teaching"][0]["extracts"]
    assert packed[0] == 0
    assert isinstance(packed[1], dict) and packed[1]["conversation_index"] == 1
