"""Estimate disjoint input blocks from a recorded chat request, without returning its text."""

import json
from collections import Counter

from leornian.agent_runtime.course_prompt import SNAPSHOT_PREFIX
from leornian.agent_runtime.policies import estimate_tokens
from leornian.shared_kernel.contracts import Contract


class ContextTokenEstimate(Contract):
    instructions: int = 0
    tool_definitions: int = 0
    materials: int = 0
    history: int = 0
    current_input: int = 0
    tool_exchange: int = 0
    other: int = 0


_CONTEXT_PREFIXES = (
    "Learning context (data): ", "Selected learning context (data): ", "Planning context (data): ",
)
_MATERIALS = {
    "materials", "bound_materials", "material_citations", "learner_selected_passage",
    "material_preparation", "material_demand", "material_goal_coverage", "rag_batches",
}
_HISTORY = {"history", "preceding_reply", "learner_stated", "delivered_teaching"}
_STRUCTURED_STAGES = {"planner.v1", "lesson.v1", "delivery_review.v1"}


def journal_fields(index, content, frames):
    if not frames or not 2 <= index <= 2 + frames or not isinstance(content, str):
        return None
    try:
        record = json.loads(content)
    except (ValueError, RecursionError):
        return None
    if not isinstance(record, dict):
        return None
    if index == 2 and isinstance(state := record.get("state"), dict):
        fields = [((), state)]
    else:
        key = "current_only" if index == 2 + frames else "updates"
        if not isinstance(operations := record.get(key), list):
            return None
        fields = []
        for entry in operations:
            if (not isinstance(entry, list) or len(entry) not in (2, 3)
                    or not isinstance(entry[1], list) or not entry[1]
                    or not all(isinstance(key, str) for key in entry[1])):
                return None
            if len(entry) == 3 and entry[0] in ("set", "append"):
                fields.append((entry[1], entry[2]))
    return fields


def estimate_context(request, stage, *, journal_frames=0):
    messages = request.get("messages")
    if (request.get("content_purged") or not isinstance(messages, list) or not messages
            or not all(isinstance(msg, dict) for msg in messages)):
        return None
    counts = Counter()

    def add(section, value):
        if value is not None and value != "":
            counts[section] += estimate_tokens(value)

    def facts(data, *, memory=False, historical=False):
        for key, value in data.items():
            if key in _MATERIALS:
                add("materials", value)
            elif key in _HISTORY or ((memory or historical) and key == "learner_messages"):
                add("history", value)
            elif key == "learner_messages":
                add("current_input", value)
            elif key == "tool_observations":
                add("tool_exchange", value)
            elif key in {"turn", "turn_evidence", "learning_memory"} and isinstance(value, dict):
                facts(value, memory=key == "learning_memory", historical=historical)
            elif key == "actual_author_input" and isinstance(value, list) and all(
                isinstance(msg, dict) and "role" in msg for msg in value
            ):
                author_stage = {"planning": "planner.v1", "lesson": "lesson.v1"}.get(
                    data.get("kind"), "tutor.v1",
                )
                conversation(value, embedded=True, request_stage=author_stage)
            elif key.endswith("_checks") or key in {"instruction", "scope_decision_rule"}:
                add("instructions", value)
            else:
                add("other", value)

    def conversation(items, *, embedded=False, request_stage=stage):
        last_answer = max((
            index for index, msg in enumerate(items)
            if msg.get("role") == "assistant" and not msg.get("tool_calls")
        ), default=-1)
        saw_current = False
        envelope_index = 0 if embedded else 1
        for index, msg in enumerate(items):
            role, content = msg.get("role"), msg.get("content")
            if (not embedded and role == "user"
                    and (fields := journal_fields(index, content, journal_frames)) is not None):
                historical = index < 1 + journal_frames
                for path, value in fields:
                    if not path:
                        facts(value, historical=historical)
                    else:
                        section = next((key for key in path if key in _MATERIALS | _HISTORY
                                        or key in {"tool_observations", "learner_messages"}
                                        or key.endswith("_checks")), path[-1])
                        facts({section: value}, historical=historical)
                saw_current = not historical
                continue
            envelope = index == envelope_index and role == "user"
            snapshot = envelope and isinstance(content, str) and content.startswith(SNAPSHOT_PREFIX)
            prefix = SNAPSHOT_PREFIX if snapshot else next((
                p for p in _CONTEXT_PREFIXES if isinstance(content, str)
                and content.startswith(p) and index == envelope_index
            ), None)
            if snapshot:
                envelope_index += 1
            if index <= last_answer and role not in {"system", "developer"} and not prefix:
                add("history", msg)
                continue
            if prefix or (role == "user" and (envelope or saw_current)
                          and isinstance(content, str) and content.startswith("{")):
                try:
                    data = json.loads(content[len(prefix or ""):])
                except (ValueError, RecursionError):
                    data = None
                if isinstance(data, dict):
                    structured = request_stage in _STRUCTURED_STAGES or (
                        "turn_evidence" in data or "turn" in data
                    )
                    repair = saw_current and (
                        "repair_strategy" in data or "completed_fragments" in data
                    )
                    if prefix or (envelope and structured) or repair:
                        facts(data)
                        continue
                if prefix:
                    add("other", content)
                    continue
            if role in {"system", "developer"}:
                add("instructions", content)
            elif role == "tool" or msg.get("tool_calls"):
                add("tool_exchange", msg)
            elif role == "user":
                add("current_input", content)
                saw_current = True
            else:
                add("other", msg)

    model_input = {"messages": messages}
    if request.get("tools"):
        add("tool_definitions", request["tools"])
        model_input["tools"] = request["tools"]
    conversation(messages)
    counts["other"] += max(0, estimate_tokens(model_input) - sum(counts.values()))
    return ContextTokenEstimate(**counts)
