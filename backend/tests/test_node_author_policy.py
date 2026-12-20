import json
from copy import deepcopy
from itertools import product

import pytest

from leornian.agent_runtime.context_compaction import CONTEXT_PREFIX
from leornian.agent_runtime.contracts import RoleSpec
from leornian.bootstrap.node_turn_context import (
    CONVERSATION_AUTHOR_POLICY,
    HELP_TASKS,
    QUIET_AUTHOR_POLICY,
    SCOPE_AUTHOR_POLICY,
    TEXT_HELP_AUTHOR_POLICY,
    scope_author_policy,
)
from leornian.bootstrap.teaching_delivery import TeachingDelivery

TOOLS = ("learning_get_context", "prepare_learning_composition", "read_course_context")


def authored(scope, *, published=True, v2=True, issues=()):
    manifest = {
        "node_turn_contract": 1, "node_pacing": True,
        "turn_scope_v2" if v2 else "turn_scope_v1": True,
        "course_context_v1": True, "debug_admission_v1": True, "node_routing_v1": True,
        "turn_scope": deepcopy(scope),
    }
    if published:
        manifest["node_conversation_history_v1"] = True
    messages = [
        {"role": "system", "content": "Original teaching instructions."},
        {"role": "user", "content": CONTEXT_PREFIX + json.dumps({"history": {}})},
        {"role": "user", "content": "A learner message that stays in data."},
    ]
    role = RoleSpec(messages=messages, allowed_tools=TOOLS, context_manifest=manifest)
    task = {
        "kind": "teaching", "fragments": [], "issues": list(issues), "candidate": None,
        "context_manifest": manifest, "author_messages": messages,
        "output_multiplier": 1, "repair_strategy": "diagnostic",
    }
    result = TeachingDelivery.author_role(role, task)
    assert role.messages == messages and role.allowed_tools == TOOLS
    return result


TEXT_SCOPES = [
    {"surface": surface, **({"debug_help": {"mode": mode}} if mode else {})}
    for surface, mode in product(("quiet", "conversation"), (None, "hint", "example", "wait"))
] + [
    {"surface": surface, "wrap_up_request": "Current learner's exact finish request.",
     "debug_help": {"mode": "example"}}
    for surface in ("quiet", "conversation")
]


@pytest.mark.parametrize("scope", TEXT_SCOPES)
def test_published_text_modes_share_system_bytes_and_read_only_tools(scope):
    baseline = authored({"surface": "conversation"})
    result = authored(scope)
    assert result.messages[0] == baseline.messages[0]
    assert result.json_output is True
    assert result.allowed_tools == baseline.allowed_tools == (
        "learning_get_context", "read_course_context",
    )
    assert json.loads(result.messages[1]["content"].removeprefix(CONTEXT_PREFIX))[
        "turn_scope"
    ] == scope
    assert "Current learner's exact finish request." not in result.messages[0]["content"]
    assert "A learner message that stays in data." not in result.messages[0]["content"]
    assert "when it is available" in result.messages[0]["content"]


@pytest.mark.parametrize("v2", [False, True])
@pytest.mark.parametrize("surface", ["anchor", "activity"])
def test_other_surfaces_keep_existing_policy_and_tools(v2, surface):
    scope = {"surface": surface, "debug_help": {"mode": "example"}}
    legacy = authored(scope, published=False, v2=v2)
    current = authored(scope, v2=v2)
    assert current.messages == legacy.messages
    assert current.allowed_tools == legacy.allowed_tools
    assert current.allowed_tools == (
        TOOLS if surface == "activity" else ("learning_get_context", "read_course_context")
    )
    assert current.json_output is legacy.json_output is False
    base = "Original base."
    expected = (
        TEXT_HELP_AUTHOR_POLICY + HELP_TASKS["example"] + " " if v2 else ""
    ) + base + SCOPE_AUTHOR_POLICY
    assert scope_author_policy(scope, base, v2=v2, published_history=True) == expected


@pytest.mark.parametrize("published,v2", [(False, True), (False, False), (True, False)])
def test_legacy_text_contract_keeps_existing_mode_specific_policies(published, v2):
    quiet = authored({"surface": "quiet"}, published=published, v2=v2)
    conversation = authored({"surface": "conversation"}, published=published, v2=v2)
    assert quiet.messages[0]["content"].startswith(QUIET_AUTHOR_POLICY)
    assert conversation.messages[0]["content"].startswith(CONVERSATION_AUTHOR_POLICY)
    assert quiet.messages[0] != conversation.messages[0]
    assert quiet.allowed_tools == ()
    assert conversation.allowed_tools == ("learning_get_context", "read_course_context")
    assert "when it is available" not in conversation.messages[0]["content"]


def test_delivery_revision_stays_in_user_tail_with_the_fixed_system():
    scope = {"surface": "quiet", "debug_help": {"mode": "hint"}}
    baseline = authored(scope)
    result = authored(scope, issues=[{
        "code": "hint_reveals_fix", "target_ref": "candidate.text",
        "repair_instruction": "Keep the decisive edit for the learner.",
    }])
    assert result.messages[0] == baseline.messages[0]
    assert result.context_manifest["course_phase"] == "author_repair"
    assert result.messages[-1]["role"] == "user"
    repair = json.loads(result.messages[-1]["content"])
    assert repair["issues"][0]["repair_instruction"] == "Keep the decisive edit for the learner."
