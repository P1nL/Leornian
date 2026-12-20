"""Explicit learner settings and their correction history; observations cannot write here."""

from datetime import UTC, datetime
from typing import Literal

from pydantic import Field

from leornian.shared_kernel.contracts import Contract
from leornian.shared_kernel.errors import BusinessError

StyleDimension = Literal["order", "detail", "questions", "practice"]
OPTIONS = {
    "order": ("先举例再讲原理", "先讲原理再举例"),
    "detail": ("先给简短回答", "逐步展开讲解"),
    "questions": ("减少主动提问", "讲完一个要点再提问"),
    "practice": ("练习由我主动提出", "讲解后给一道练习"),
}


class StyleInput(Contract):
    expected_revision: int = Field(ge=0)
    choice: str = Field(max_length=40)


class StyleEdit(Contract):
    dimension: StyleDimension
    choice: str
    revision: int
    edited_at: datetime


class TeachingStyle:
    def __init__(self, db):
        self.db = db

    def current(self, actor, before=None, *, scope="global"):
        return self.db.execute(
            "SELECT DISTINCT ON (dimension) dimension,choice,revision,edited_at "
            "FROM tutor.teaching_style_edits WHERE actor_id=%s AND scope=%s "
            "AND edited_at<=coalesce(%s,now()) "
            "ORDER BY dimension,revision DESC",
            (actor.id, scope, before),
        ).fetchall()

    def applicable(self, actor, before, framework, plan_id):
        scopes = ["global"]
        if framework:
            scopes.append(f"subject:{framework}")
        if plan_id:
            scopes.append(f"course:{plan_id}")
        rows = self.db.execute(
            "SELECT DISTINCT ON (scope,dimension) scope,dimension,choice,revision "
            "FROM tutor.teaching_style_edits WHERE actor_id=%s AND scope=ANY(%s) "
            "AND edited_at<=%s ORDER BY scope,dimension,revision DESC",
            (actor.id, scopes, before),
        ).fetchall()
        applicable = {}
        for row in sorted(rows, key=lambda item: scopes.index(item["scope"])):
            if row["choice"]:
                applicable[row["dimension"]] = row
        return [applicable[dimension] for dimension in sorted(applicable)]

    def history(self, actor, *, scope="global"):
        return self.db.execute(
            "SELECT dimension,choice,revision,edited_at FROM tutor.teaching_style_edits "
            "WHERE actor_id=%s AND scope=%s ORDER BY edited_at DESC,dimension LIMIT 100",
            (actor.id, scope),
        ).fetchall()

    def debug_trace(self, actor):
        return self.db.execute(
            "SELECT t.id AS turn_id,t.conversation_id,t.debug_help_choice->>'mode' AS mode,"
            "t.debug_help_choice->>'source' AS basis,t.debug_help_choice->>'quote' AS quote,"
            "coalesce(t.debug_help_choice->'condition'->>'text','') AS condition "
            "FROM tutor.turns t JOIN tutor.conversations c ON c.id=t.conversation_id "
            "WHERE c.actor_id=%s AND t.completed_at IS NOT NULL AND t.teaching_intent_id IS NULL "
            "AND t.debug_help_choice->>'admission_version'='1' AND t.debug_help_choice ? 'quote' "
            "AND t.debug_help_choice->>'admission_call_id' IS NOT NULL "
            "ORDER BY t.created_at DESC LIMIT 100",
            (actor.id,),
        ).fetchall()

    def defaults(self, actor):
        from leornian.modules.tutor.debug_help import learner_debugging_preferences

        value = learner_debugging_preferences(
            self.db, actor, datetime.now(UTC), verified_requests=True
        )
        groups = [("", value["default"]), *((c["text"], c["default"]) for c in value["conditions"])]
        return [
            {"condition": condition, **{k: entry[k] for k in ("mode", "basis", "turn_ids")}}
            for condition, entry in groups
            if entry
        ]

    def feedback(self, actor, turn_id, value):
        row = self.db.execute(
            "SELECT t.id FROM tutor.turns t JOIN tutor.conversations c ON c.id=t.conversation_id "
            "WHERE c.actor_id=%s AND t.id=%s AND t.purpose='teaching' "
            "AND t.completed_at IS NOT NULL "
            "AND t.assistant_text IS NOT NULL",
            (actor.id, turn_id),
        ).fetchone()
        if not row:
            raise BusinessError("not_found", "没有可反馈的已发布讲解。")
        self.db.execute(
            "INSERT INTO tutor.strategy_feedback(actor_id,turn_id,value) VALUES(%s,%s,%s) "
            "ON CONFLICT (actor_id,turn_id) DO UPDATE SET value=excluded.value",
            (actor.id, turn_id, value),
        )
        return {"turn_id": turn_id, "value": value}

    def feedback_history(self, actor):
        return self.db.execute(
            "SELECT f.turn_id,f.value,t.user_text AS question,t.conversation_id "
            "FROM tutor.strategy_feedback f JOIN tutor.turns t ON t.id=f.turn_id "
            "WHERE f.actor_id=%s ORDER BY t.created_at DESC LIMIT 100",
            (actor.id,),
        ).fetchall()

    def edit(self, actor, dimension, data, *, scope="global"):
        if data.choice and data.choice not in OPTIONS[dimension]:
            raise BusinessError("invalid_request", "请选择已列出的教学方式。")
        prior = next((
            r for r in self.current(actor, scope=scope) if r["dimension"] == dimension
        ), None)
        if (
            prior
            and prior["revision"] == data.expected_revision + 1
            and prior["choice"] == data.choice
        ):
            return prior
        if (prior["revision"] if prior else 0) != data.expected_revision:
            raise BusinessError("stale_version", "教学设置已更改，请重新读取。")
        return self.db.execute(
            "INSERT INTO tutor.teaching_style_edits(actor_id,dimension,revision,choice,scope) "
            "VALUES (%s,%s,%s,%s,%s) RETURNING dimension,revision,choice,edited_at",
            (actor.id, dimension, data.expected_revision + 1, data.choice, scope),
        ).fetchone()
