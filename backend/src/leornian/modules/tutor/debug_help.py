"""Learning how a student asks for debugging help, from checked learner choices."""

from datetime import timedelta

HABIT_WINDOW = timedelta(days=30)


def _bucket_default(choices, before):
    requests = []
    for item in choices:
        scope = item["scope"]
        if scope == "standing":
            if item["mode"] == "clear":
                break  # Only choices after this reset can form another default.
            return {"mode": item["mode"], "basis": "stated", "turn_ids": [str(item["id"])]}
        if scope == "request" and before - item["created_at"] <= HABIT_WINDOW:
            requests.append(item)
    inferred, recent = None, {}
    for item in reversed(requests):
        context = (item["conversation_id"], item["node_key"])
        recent.pop(context, None)
        recent[context] = item
        if len(recent) > 2:
            del recent[next(iter(recent))]
        if len(recent) == 2 and all(other["mode"] == item["mode"] for other in recent.values()):
            inferred = {"mode": item["mode"], "basis": "inferred",
                        "turn_ids": [str(other["id"]) for other in reversed(recent.values())]}
    return inferred


def debugging_preferences(choices, before):
    """Group newest-first learner choices using only facts available at the cutoff."""
    global_choices, conditions, order = [], {}, {}
    for index, item in enumerate(choices):
        condition = item.get("condition")
        if item["scope"] == "standing" and item["mode"] == "clear" and not condition:
            break
        if item["scope"] != "standing" and not (
            item["scope"] == "request" and before - item["created_at"] <= HABIT_WINDOW
        ):
            continue
        order[str(item["id"])] = index
        if condition:
            bucket = conditions.setdefault(str(condition["id"]), {
                "id": str(condition["id"]), "text": condition["text"], "choices": [],
            })
            bucket["choices"].append(item)
        else:
            global_choices.append(item)
    default = _bucket_default(global_choices, before)
    result = []
    for bucket in conditions.values():
        scoped = _bucket_default(bucket["choices"], before)
        if scoped:
            scoped["condition_id"] = bucket["id"]
        stated = [
            item for item in (default, scoped) if item and item["basis"] == "stated"
        ]
        effective = (
            min(stated, key=lambda item: order[item["turn_ids"][0]])
            if stated else scoped or default
        )
        result.append({"id": bucket["id"], "text": bucket["text"], "default": effective})
    return {"default": default, "conditions": result}


def select_debugging_default(preferences, condition_id=None):
    if condition_id is None:
        return preferences["default"]
    for condition in preferences["conditions"]:
        if condition["id"] == str(condition_id):
            return condition["default"]
    raise ValueError("Unknown debugging preference condition.")


def debugging_default(choices, before, condition_id=None):
    return select_debugging_default(debugging_preferences(choices, before), condition_id)


def learner_debugging_preferences(connection, actor, before, *, verified_requests=False):
    rows = connection.execute(
        "SELECT t.id,t.conversation_id,t.context_focus->>'node_key' AS node_key,t.created_at,"
        "t.debug_help_choice->>'mode' AS mode,t.debug_help_choice->>'source' AS scope,"
        "t.debug_help_choice->'condition' AS condition "
        "FROM tutor.turns t JOIN tutor.conversations c ON c.id=t.conversation_id "
        "WHERE c.actor_id=%s AND t.debug_help_choice IS NOT NULL AND t.teaching_intent_id IS NULL "
        "AND t.created_at<%s AND t.completed_at<=%s AND (t.debug_help_choice->>'source'='standing' "
        "OR (t.debug_help_choice->>'source'='request' AND t.created_at>=%s)) "
        "AND (NOT %s OR t.debug_help_choice->>'source'<>'request' OR "
        "(t.debug_help_choice->>'admission_version'='1' "
        "AND t.debug_help_choice->>'admission_call_id' IS NOT NULL)) "
        "ORDER BY t.created_at DESC,t.id DESC",
        (actor.id, before, before, before - HABIT_WINDOW, verified_requests),
    )
    return debugging_preferences(rows, before)


def learner_debugging_default(connection, actor, before, condition_id=None, *,
                              verified_requests=False):
    return select_debugging_default(
        learner_debugging_preferences(
            connection, actor, before, verified_requests=verified_requests,
        ), condition_id,
    )


def current_failures(outcomes):
    """Owner reports arrive newest first. A later report replaces only its editor/language."""
    seen, failures = set(), []
    for row in outcomes:
        editor = (row["component_id"], row["language"])
        if editor not in seen and (
            row["outcome"] in {"timeout", "output_limit"}
            or row["outcome"] == "completed" and row["exit_code"] not in (None, 0)
        ):
            failures.append(row["command_id"])
        seen.add(editor)
    return failures
