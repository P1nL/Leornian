import json

from leornian.agent_runtime.context_compaction import (
    CONTEXT_PREFIX,
    encode,
)
from leornian.agent_runtime.course_layouts import (
    _COURSE_CURRICULUM_FIELDS,
    _SNAPSHOT_FIELDS,
    HISTORY_PHASES,
    SNAPSHOT_PREFIX,
    STABLE_SNAPSHOT_RULE,
)
from leornian.agent_runtime.policies import estimate_tokens


def ordered(data, first=(), last=()):
    return {
        key: data[key] for key in dict.fromkeys(
            (*first, *(key for key in data if key not in last), *last)
        ) if key in data
    }


def _canonical(value):
    if isinstance(value, dict):
        return {key: _canonical(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return [_canonical(item) for item in value]
    return value


def _snapshot_request(request, snapshot, data, *, system, rule, author, shared_instructions):
    messages = request["messages"]
    blocks = [rule]
    for instruction in shared_instructions:
        if instruction and instruction in system:
            system = system.replace(instruction, "", 1)
            blocks.append(instruction.strip())
    return {**request, "messages": [
        {**messages[0], "content": "\n\n".join([*blocks, system])},
        {"role": "user", "content": SNAPSHOT_PREFIX + encode(snapshot)},
        {**messages[1], "content": (CONTEXT_PREFIX if author else "") + encode(data)},
        *messages[2:],
    ]}


def _pack_snapshot(request, snapshot, data, *, policy, **options):
    packed = _snapshot_request(request, snapshot, data, **options)
    if policy:
        if estimate_tokens(packed) * policy.get("estimator_factor", 1.0) > policy["input_limit"]:
            return request
    elif len(json.dumps(packed, ensure_ascii=False).encode()) > 64000:
        return request
    return packed


def _delivery_records(history):
    groups = history.get("delivered_teaching")
    if not isinstance(groups, list) or "delivered_records" in history:
        return []
    by_content = {}
    locations = []
    updated_groups = []
    for group in groups:
        if not isinstance(group, dict) or not isinstance(group.get("extracts"), list):
            updated_groups.append(group)
            continue
        updated = {**group, "extracts": list(group["extracts"])}
        updated_groups.append(updated)
        for index, entry in enumerate(updated["extracts"]):
            if (isinstance(entry, dict) and isinstance(entry.get("turn_id"), str)
                    and isinstance(entry.get("completed_at"), str)):
                record = _canonical(entry)
                content = encode(record)
                by_content.setdefault(content, record)
                locations.append((updated["extracts"], index, content))
    if not by_content:
        return []
    entries = sorted(
        by_content.items(),
        key=lambda item: (item[1]["completed_at"], item[1]["turn_id"], item[0]),
    )
    positions = {content: index for index, (content, _) in enumerate(entries)}
    for extracts, index, content in locations:
        extracts[index] = {"ref": f"history.delivered_records[{positions[content]}]"}
    history["delivered_teaching"] = updated_groups
    return [record for _, record in entries]


def stable_prefix(request, *, phase, policy=None, shared_instructions=()):
    """Partition the final visible evidence while keeping each source list's selection order."""
    messages = request["messages"]
    if phase not in HISTORY_PHASES or len(messages) < 2:
        return request
    text = messages[1].get("content")
    if not isinstance(text, str) or text.startswith(SNAPSHOT_PREFIX):
        return request
    author = text.startswith(CONTEXT_PREFIX)
    if not author and phase not in {"review", "re_review", "review_format_repair"}:
        return request
    data = json.loads(text.removeprefix(CONTEXT_PREFIX))
    facts = data if author else data.get("turn_evidence", data.get("turn"))
    if not isinstance(facts, dict):
        return request
    snapshot = {}
    fields = {**_SNAPSHOT_FIELDS, "node": ("goal",)}
    for group in ("materials", "response_language", "explicit_teaching_style",
                  "workspace", "observations", "node"):
        if group in {"response_language", "explicit_teaching_style"}:
            if group in facts:
                snapshot[group] = facts.pop(group)
            continue
        source = facts.get(group)
        if not isinstance(source, dict):
            continue
        selected = {name: _canonical(source.pop(name)) for name in fields[group]
                    if name in source}
        if selected:
            snapshot[group] = selected
            if not source:
                del facts[group]
    node = facts.get("node")
    curriculum = node.get("curriculum") if isinstance(node, dict) else None
    if isinstance(curriculum, dict):
        selected = {name: _canonical(curriculum.pop(name)) for name in _COURSE_CURRICULUM_FIELDS
                    if name in curriculum}
        if selected:
            snapshot.setdefault("node", {})["curriculum"] = selected
            if not curriculum:
                del node["curriculum"]
            if not node:
                del facts["node"]
    history = facts.get("history")
    records = _delivery_records(history) if isinstance(history, dict) else []
    if records:
        snapshot["history"] = {"delivered_records": records}
    if not snapshot:
        return request
    if not author:
        envelope = "turn_evidence" if "turn_evidence" in data else "turn"
        review_prefix = {}
        for name in list(data):
            if name == envelope:
                break
            review_prefix[name] = data.pop(name)
        snapshot = {**review_prefix, envelope: snapshot}
    return _pack_snapshot(
        request, snapshot, data, system=messages[0]["content"], rule=STABLE_SNAPSHOT_RULE,
        author=author, shared_instructions=shared_instructions, policy=policy,
    )
