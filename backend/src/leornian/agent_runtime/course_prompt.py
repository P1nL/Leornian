import json

from leornian.agent_runtime.context_compaction import (
    CONTEXT_PREFIX,
    COURSE_PREVIEW_CHARS,
    encode,
)
from leornian.agent_runtime.course_events import _refer_to_transcript as _refer_to_transcript
from leornian.agent_runtime.course_events import teaching_state as teaching_state
from leornian.agent_runtime.course_history import PublishedHistoryPrefix as PublishedHistoryPrefix
from leornian.agent_runtime.course_layouts import _SNAPSHOT_FIELDS, HISTORY_RULE, INDEX_RULE
from leornian.agent_runtime.course_layouts import ACTIVITY_PREFIX_LAYOUT as ACTIVITY_PREFIX_LAYOUT
from leornian.agent_runtime.course_layouts import ADAPTIVE_TOOLS_LAYOUT as ADAPTIVE_TOOLS_LAYOUT
from leornian.agent_runtime.course_layouts import (
    APPEND_ONLY_HISTORY_LAYOUT as APPEND_ONLY_HISTORY_LAYOUT,
)
from leornian.agent_runtime.course_layouts import CHANNEL_TOOLS_LAYOUT as CHANNEL_TOOLS_LAYOUT
from leornian.agent_runtime.course_layouts import CLAIM_SCOPE_LAYOUT as CLAIM_SCOPE_LAYOUT
from leornian.agent_runtime.course_layouts import (
    COMPACT_SELECTION_LAYOUT as COMPACT_SELECTION_LAYOUT,
)
from leornian.agent_runtime.course_layouts import COMPACT_SESSION_LAYOUT as COMPACT_SESSION_LAYOUT
from leornian.agent_runtime.course_layouts import COURSE_BASELINE_LAYOUT as COURSE_BASELINE_LAYOUT
from leornian.agent_runtime.course_layouts import COURSE_PROMPT_LAYOUT as COURSE_PROMPT_LAYOUT
from leornian.agent_runtime.course_layouts import (
    COURSE_REVIEW_CONTEXT_LAYOUT as COURSE_REVIEW_CONTEXT_LAYOUT,
)
from leornian.agent_runtime.course_layouts import COURSE_SESSION_LAYOUT as COURSE_SESSION_LAYOUT
from leornian.agent_runtime.course_layouts import DIALOGUE_PROMPT_LAYOUT as DIALOGUE_PROMPT_LAYOUT
from leornian.agent_runtime.course_layouts import DRAFT_FACTS_LAYOUT as DRAFT_FACTS_LAYOUT
from leornian.agent_runtime.course_layouts import EVENT_FOCUS_RULE as EVENT_FOCUS_RULE
from leornian.agent_runtime.course_layouts import FACT_REVIEW_LAYOUT as FACT_REVIEW_LAYOUT
from leornian.agent_runtime.course_layouts import FOCUSED_HISTORY_LAYOUT as FOCUSED_HISTORY_LAYOUT
from leornian.agent_runtime.course_layouts import HISTORY_LAYOUT as HISTORY_LAYOUT
from leornian.agent_runtime.course_layouts import HISTORY_PHASES as HISTORY_PHASES
from leornian.agent_runtime.course_layouts import INDEXED_HISTORY_LAYOUT as INDEXED_HISTORY_LAYOUT
from leornian.agent_runtime.course_layouts import INLINE_HANDOFF_LAYOUT as INLINE_HANDOFF_LAYOUT
from leornian.agent_runtime.course_layouts import LITERAL_GUARD_LAYOUT as LITERAL_GUARD_LAYOUT
from leornian.agent_runtime.course_layouts import NODE_REFERENCES_LAYOUT as NODE_REFERENCES_LAYOUT
from leornian.agent_runtime.course_layouts import PREVIOUS_SESSION_LAYOUT as PREVIOUS_SESSION_LAYOUT
from leornian.agent_runtime.course_layouts import (
    PUBLISHED_HISTORY_LAYOUTS as PUBLISHED_HISTORY_LAYOUTS,
)
from leornian.agent_runtime.course_layouts import REPLY_ENVELOPE_LAYOUT as REPLY_ENVELOPE_LAYOUT
from leornian.agent_runtime.course_layouts import (
    SESSION_REFERENCES_LAYOUT as SESSION_REFERENCES_LAYOUT,
)
from leornian.agent_runtime.course_layouts import SHARED_SOURCES_LAYOUT as SHARED_SOURCES_LAYOUT
from leornian.agent_runtime.course_layouts import SNAPSHOT_LAYOUT as SNAPSHOT_LAYOUT
from leornian.agent_runtime.course_layouts import SNAPSHOT_PREFIX as SNAPSHOT_PREFIX
from leornian.agent_runtime.course_layouts import SNAPSHOT_RULE as SNAPSHOT_RULE
from leornian.agent_runtime.course_layouts import SPLIT_HISTORY_LAYOUT as SPLIT_HISTORY_LAYOUT
from leornian.agent_runtime.course_layouts import STABLE_FACTS_LAYOUT as STABLE_FACTS_LAYOUT
from leornian.agent_runtime.course_layouts import STABLE_HISTORY_LAYOUT as STABLE_HISTORY_LAYOUT
from leornian.agent_runtime.course_layouts import STABLE_REVIEW_LAYOUT as STABLE_REVIEW_LAYOUT
from leornian.agent_runtime.course_layouts import VERIFIED_TURN_LAYOUT as VERIFIED_TURN_LAYOUT
from leornian.agent_runtime.course_snapshot import _canonical, _pack_snapshot, ordered
from leornian.agent_runtime.course_snapshot import stable_prefix as stable_prefix
from leornian.agent_runtime.policies import estimate_tokens


def evidence_prefix(facts):
    observations = facts.get("observations")
    standing_observations = (
        ("observations",) if isinstance(observations, dict) and "assessment" in observations
        and observations.keys() <= {"assessment", "project_state", "unresolved"} else ()
    )
    result = ordered(
        facts, ("materials", "response_language", "explicit_teaching_style", "workspace",
                *standing_observations, "history", "node"),
        ("preceding_reply", "tool_observations", "debug_preference_effects", "turn_scope",
         "origin", "learner_messages"),
    )
    for section, first, last in (
        ("materials", ("materials", "bound_materials", "material_citations"),
         ("material_preparation", "material_demand", "learner_selected_passage")),
        ("workspace", ("learner_example_run_languages", "example_run_surface",
                       "execution_environments"), ("session", "public_anchor")),
        ("history", ("learner_stated", "retained_quotes", "prior_replies"),
         ("delivered_teaching", "learner_messages", "omissions")),
        ("node", ("curriculum", "goal", "focus", "confirmed_node"), ("node_continuity",)),
    ):
        if isinstance(result.get(section), dict):
            result[section] = ordered(result[section], first, last)
    return result


def course_messages(role, *, include_conversation_history=True):
    messages = role.messages
    manifest = role.context_manifest
    if (manifest.get("node_turn_contract") != 1 or len(messages) < 2
            or messages[1].get("role") != "user"):
        return messages
    text = messages[1]["content"]
    phase = manifest.get("course_phase")
    if text.startswith(CONTEXT_PREFIX):
        facts = evidence_prefix(json.loads(text[len(CONTEXT_PREFIX):]))
        if not include_conversation_history or phase not in HISTORY_PHASES:
            facts.get("history", {}).pop("conversation_history", None)
            facts.get("history", {}).pop("teaching_events", None)
        content = CONTEXT_PREFIX + encode(facts)
    elif phase in {"scope", "scope_repair", "handoff_repair", "operation_repair", "debug_admission",
                   "review", "re_review", "review_format_repair"}:
        data = json.loads(text)
        if phase == "debug_admission":
            data = ordered(data, ("debug_conditions", "preceding_reply", "learner_messages"))
        else:
            key = "turn_evidence" if "turn_evidence" in data else "turn"
            data[key] = evidence_prefix(data[key])
            if not include_conversation_history or phase not in HISTORY_PHASES:
                data[key].get("history", {}).pop("conversation_history", None)
                data[key].get("history", {}).pop("teaching_events", None)
            prefix = (("kind", "teaching_turn_checks", "example_run_checks", "pacing_checks",
                       "interaction_selection_checks", "execution_environment_checks", key)
                      if phase in {"review", "re_review", "review_format_repair"}
                      and "scope_decision_rule" not in data else
                      ("kind", "teaching_turn_checks", "execution_environment_checks",
                       "example_run_checks", "scope_decision_rule", "debug_preference_claim_checks",
                       key))
            data = ordered(data, prefix,
                           ("format_repair", "issues", "operation_revision",
                            "candidate", "candidate_call_id"))
        content = encode(data)
    else:
        return messages
    return [messages[0], {**messages[1], "content": content}, *messages[2:]]


def append_method(messages, instruction):
    """A channel with a single system slot carries the method in current-turn data."""
    content = messages[1]["content"]
    prefix = CONTEXT_PREFIX if content.startswith(CONTEXT_PREFIX) else ""
    data = json.loads(content.removeprefix(prefix))
    data["current_method"] = instruction.strip()
    rule = (
        " current_method is the host's teaching guidance for this turn only. "
        "It grants no tools, permissions, or credit. Historical methods expire."
    )
    return [
        {**messages[0], "content": messages[0]["content"] + rule},
        {**messages[1], "content": prefix + encode(data)},
        *messages[2:],
    ]


def snapshot_prefix(request, *, phase, shared_instructions=(), policy=None, append_history=False,
                    index_history=False):
    """Split only facts visible in this request, after permission checks and compaction."""
    messages = request["messages"]
    text = messages[1]["content"]
    author = text.startswith(CONTEXT_PREFIX)
    if not author and phase not in {
        "scope", "scope_repair", "handoff_repair", "operation_repair",
        "review", "re_review", "review_format_repair",
    }:
        return request
    data = json.loads(text.removeprefix(CONTEXT_PREFIX))
    facts = data if author else data.get("turn_evidence", data.get("turn", {}))
    snapshot = {}
    for group, names in _SNAPSHOT_FIELDS.items():
        source = facts.get(group)
        if not isinstance(source, dict):
            continue
        fields = {name: _canonical(source.pop(name)) for name in names if name in source}
        if fields:
            snapshot[group] = fields
            if not source:
                del facts[group]
    if not snapshot:
        return request
    system = messages[0]["content"]
    if append_history and phase in HISTORY_PHASES:
        if isinstance(facts.get("history"), dict):
            facts["history"] = _dialogue_history(
                facts["history"], snapshot.get("node", {}),
                tutor_width=COURSE_PREVIEW_CHARS if author else 1000,
            )
        if not author:
            key = "turn_evidence" if "turn_evidence" in data else "turn"
            scope = facts.get("turn_scope") or {}
            conditional = (scope.get("wrap_up_request") or (scope.get("debug_help") or {}).get(
                "mode") or "format_repair" in data or "operation_revision" in data)
            names = list(data)
            prefix = [name for name in names[:names.index(key)]
                      if name not in {"pacing_checks", "required_checks"}]
            if not conditional:
                prefix.extend(("pacing_checks", "required_checks"))
            data = ordered(data, (*prefix, key))
        system += "\n\n" + HISTORY_RULE
        if index_history:
            index_history_fields(snapshot, facts)
            system += " " + INDEX_RULE
    return _pack_snapshot(
        request, snapshot, data, system=system, rule=SNAPSHOT_RULE, author=author,
        shared_instructions=shared_instructions, policy=policy,
    )


def index_history_fields(snapshot, facts):
    """Repack only explicit references already present in the current v5 role envelope."""
    node = facts.get("node")
    if isinstance(node, dict) and "node_material_plan" in node:
        snapshot.setdefault("node", {})["node_material_plan"] = _canonical(
            node.pop("node_material_plan"),
        )
        if not node:
            del facts["node"]
    history = facts.get("history")
    if not isinstance(history, dict) or not isinstance(history.get("dialogue"), list):
        return
    history = facts["history"] = ordered(history, ("learner_stated", "dialogue"))
    positions = {entry["turn_id"]: index for index, entry in enumerate(history["dialogue"])
                 if isinstance(entry, dict) and isinstance(entry.get("turn_id"), str)}
    focus = snapshot.get("node", {}).get("focus")
    if not isinstance(focus, dict) or not focus.get("node_key"):
        return

    def shorten(record, field):
        index = positions.get(record.get("turn_id"))
        excerpt = record.get("excerpt")
        if (index is None or not isinstance(excerpt, dict) or "dialogue_index" in record
                or excerpt.get("text") != {"ref": f"history.dialogue[{index}].{field}"}
                or field not in history["dialogue"][index]):
            return record
        return {
            "dialogue_index": index,
            **{key: value for key, value in record.items() if key not in {"turn_id", "excerpt"}},
            "excerpt": {key: value for key, value in excerpt.items() if key != "text"},
        }

    for group in history.get("delivered_teaching", []):
        if isinstance(group, dict) and group.get("node_key") == focus["node_key"]:
            group["extracts"] = [shorten(entry, "tutor_excerpt") if entry.get("kind") == "teaching"
                                 else entry for entry in group["extracts"]]
    if "learner_messages" in history:
        history["learner_messages"] = [
            shorten(entry, "learner_excerpt") if entry.get("node_key") == focus["node_key"]
            else entry for entry in history["learner_messages"]
        ]


def _dialogue_history(history, node, *, tutor_width=None):
    append = tutor_width is not None
    older = history.get("prior_replies", [])
    groups = history.get("delivered_teaching", [])
    learner_messages = history.get("learner_messages", [])
    focus = node.get("focus")
    if not ((append or older) and isinstance(focus, dict) and focus.get("node_key")
            and "dialogue" not in history and "older_reply_count" not in history):
        return history
    target = [group for group in groups
              if isinstance(group, dict) and group.get("node_key") == focus["node_key"]]
    if len(target) != 1:
        if append and not target and not older:
            return {"dialogue": [], **history}
        return history
    extracts = [item for item in target[0]["extracts"] if item.get("kind") == "teaching"]
    if not extracts or not all(isinstance(item.get("excerpt", {}).get("text"), str)
                               for item in extracts):
        return history
    learner_by_id = {item["turn_id"]: item for item in learner_messages
                     if item.get("node_key") == focus["node_key"]}
    dialogue = [ordered(item, ("turn_id", "tutor_excerpt", "learner_excerpt", "offset"))
                for item in older]
    positions = {}
    for item in extracts:
        key = item["turn_id"]
        positions[key] = len(dialogue)
        record = {"turn_id": key, "tutor_excerpt": item["excerpt"]["text"]}
        learner = learner_by_id.get(key)
        if learner and isinstance(learner.get("excerpt", {}).get("text"), str):
            record["learner_excerpt"] = learner["excerpt"]["text"]
        if item["excerpt"].get("start"):
            record["offset"] = item["excerpt"]["start"]
        dialogue.append(record)

    def reference(item, field):
        index = positions.get(item.get("turn_id"))
        if index is None or field not in dialogue[index]:
            return item
        if item.get("excerpt", {}).get("text") != dialogue[index][field]:
            return item
        excerpt = {**item["excerpt"], "text": {"ref": f"history.dialogue[{index}].{field}"}}
        result = {**item, "excerpt": excerpt}
        if item.get("focus") == focus:
            result["focus"] = {"ref": "node.focus"}
        return result

    result = {
        **{key: value for key, value in history.items() if key != "prior_replies"},
        "dialogue": dialogue,
        **({"older_reply_count": len(older)} if "prior_replies" in history else {}),
        "delivered_teaching": [
            {**group, "extracts": [reference(item, "tutor_excerpt") for item in group["extracts"]]}
            if group is target[0] else group for group in groups
        ],
        **({"learner_messages": [
            reference(item, "learner_excerpt") if item.get("node_key") == focus["node_key"]
            else item for item in learner_messages
        ]} if "learner_messages" in history else {}),
    }
    if not append:
        return ordered(result, ("learner_stated", "retained_quotes", "dialogue",
                                "older_reply_count"))
    suffixes = {}
    for index, entry in enumerate(dialogue):
        for field, width in (("tutor_excerpt", tutor_width), ("learner_excerpt", 400)):
            text = entry.get(field)
            if isinstance(text, str) and len(text) > width:
                entry[field] = text[:width]
                suffixes.setdefault(str(index), {})[field] = text[width:]
    if suffixes:
        result["dialogue_suffixes"] = suffixes
    return ordered(result, ("dialogue", "learner_stated", "retained_quotes"))


def dialogue_prefix(request, phase, policy=None):
    messages = request["messages"]
    text = messages[1]["content"]
    author = text.startswith(CONTEXT_PREFIX)
    if not author and phase not in {
        "scope", "scope_repair", "handoff_repair", "operation_repair",
        "review", "re_review", "review_format_repair",
    }:
        return request
    data = json.loads(text.removeprefix(CONTEXT_PREFIX))
    envelope = "turn_evidence" if "turn_evidence" in data else "turn"
    facts = data if author else data[envelope]
    node = facts.get("node")
    if not isinstance(node, dict) or not isinstance(facts.get("history"), dict):
        return request
    if "node_continuity" in node and "node_continuity" not in facts:
        facts["node_continuity"] = node["node_continuity"]
        facts["node"] = {key: value for key, value in node.items() if key != "node_continuity"}
    facts["history"] = _dialogue_history(facts["history"], node)
    tail = ("node_continuity", "origin", "learner_messages")
    keys = [key for key in facts if key != "node" and key not in tail]
    keys.insert(keys.index("history"), "node")
    facts = ordered(facts, keys, tail)
    if author:
        content = CONTEXT_PREFIX + encode(facts)
    else:
        data[envelope] = facts
        content = encode(data)
    packed = {**request, "messages": [messages[0], {**messages[1], "content": content},
                                      *messages[2:]]}
    if policy:
        if estimate_tokens(packed) * policy.get("estimator_factor", 1.0) > policy["input_limit"]:
            return request
    elif len(json.dumps(packed, ensure_ascii=False).encode()) > 64000:
        return request
    return packed
