"""Read a single published teaching event for a route handbook."""

from leornian.modules.tutor.contracts import TeachingFocus


def _published_node_turn(connection, actor, turn_id):
    return connection.execute(
        "SELECT t.id,t.conversation_id,c.goal_id,t.context_focus,t.completed_at,"
        "CASE WHEN t.teaching_intent_id IS NULL THEN left(t.user_text,180) END AS learner,"
        "left(t.assistant_text,240) AS teaching,f.value AS feedback "
        "FROM tutor.turns t JOIN tutor.conversations c ON c.id=t.conversation_id "
        "LEFT JOIN tutor.strategy_feedback f ON f.turn_id=t.id AND f.actor_id=c.actor_id "
        "WHERE c.actor_id=%s AND t.id=%s AND t.purpose='teaching' "
        "AND t.context_focus->>'kind'='node' AND t.selected_passage IS NULL "
        "AND t.completed_at IS NOT NULL AND t.assistant_text IS NOT NULL",
        (actor.id, turn_id),
    ).fetchone()


def changed_feedback_focus(connection, actor, turn_id, value):
    """Read the old value while the feedback writer holds the actor lock."""
    row = _published_node_turn(connection, actor, turn_id)
    if row and row["feedback"] != value:
        return TeachingFocus.model_validate(row["context_focus"])
    return None


def teaching_evidence(connection, actor, *, plan_id, revision, node_key, kind, ref):
    """The caller checks current course and material access before using these excerpts."""
    if kind not in {"teaching", "feedback", "finish"}:
        return None
    turn_id = ref
    if kind == "finish":
        command = connection.execute(
            "SELECT s.command->>'after_turn_id' AS turn_id,s.conversation_id "
            "FROM tutor.teaching_session_commands s "
            "JOIN tutor.conversations c ON c.id=s.conversation_id "
            "WHERE c.actor_id=%s AND s.client_action_id=%s AND s.command->>'action'='finish_node' "
            "AND s.command->'focus'->>'kind'='node' AND s.command->'focus'->>'plan_id'=%s "
            "AND s.command->'focus'->>'expected_plan_revision'=%s "
            "AND s.command->'focus'->>'node_key'=%s",
            (actor.id, ref, str(plan_id), str(revision), node_key),
        ).fetchone()
        if not command:
            return None
        turn_id = command["turn_id"]
    row = _published_node_turn(connection, actor, turn_id)
    if not row or (kind == "finish" and row["conversation_id"] != command["conversation_id"]):
        return None
    focus = row["context_focus"]
    if (focus["plan_id"] != str(plan_id) or focus["expected_plan_revision"] != revision
            or focus["node_key"] != node_key):
        return None
    feedback = row["feedback"] if kind == "feedback" else None
    if kind == "feedback" and not feedback:
        return None
    if feedback:
        label = {"helped": "有帮助", "not_helped": "没有帮助", "unsure": "不确定"}[feedback]
        detail = f"学员反馈这次讲解「{label}」"
    elif kind == "finish":
        detail = "学员确认结束本节点"
    else:
        detail = "学员本轮提问或说明" if row["learner"] else "导师已讲解"
    quote = " ".join((row["learner"] or row["teaching"]).split())
    return {
        "turn_id": str(row["id"]), "conversation_id": str(row["conversation_id"]),
        "goal_id": str(row["goal_id"]), "completed_at": row["completed_at"].isoformat(),
        "focus": focus, "learner": row["learner"] or "", "teaching": row["teaching"],
        "feedback": feedback,
        "detail": f"{detail} · {quote[:90]}" if quote else detail,
    }
