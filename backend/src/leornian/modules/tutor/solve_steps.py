from typing import Literal
from uuid import UUID

from pydantic import Field

from leornian.modules.tutor.application import Tutor
from leornian.modules.tutor.infrastructure import PgTutorStore
from leornian.shared_kernel.contracts import Contract
from leornian.shared_kernel.errors import BusinessError


class SolveStep(Contract):
    id: UUID
    question: str = Field(min_length=1, max_length=600)
    kind: Literal["try", "done", "replan"]
    detail: str = Field(min_length=1, max_length=1800)


class SolveSteps:
    def __init__(self, db):
        self.db = db

    def list(self, actor, conversation_id, before=None):
        Tutor(PgTutorStore(self.db)).get(actor, conversation_id)
        return self.db.execute(
            "SELECT id,question,kind,detail FROM tutor.solve_steps "
            "WHERE conversation_id=%s AND created_at<=coalesce(%s,now()) "
            "ORDER BY created_at DESC,id DESC LIMIT 40",
            (conversation_id, before),
        ).fetchall()

    def save(self, actor, conversation_id, step):
        Tutor(PgTutorStore(self.db)).get(actor, conversation_id)
        self.db.execute(
            "INSERT INTO tutor.solve_steps(conversation_id,id,question,kind,detail) "
            "VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            (conversation_id, step.id, step.question, step.kind, step.detail),
        )
        row = self.db.execute(
            "SELECT id,question,kind,detail FROM tutor.solve_steps "
            "WHERE conversation_id=%s AND id=%s",
            (conversation_id, step.id),
        ).fetchone()
        if row != step.model_dump():
            raise BusinessError("idempotency_conflict", "步骤身份已被使用。")
        return row

    def tasks(self, actor, conversation_id):
        Tutor(PgTutorStore(self.db)).get(actor, conversation_id)
        return self.db.execute(
            "SELECT id,text,done,revision FROM tutor.course_tasks WHERE conversation_id=%s "
            "ORDER BY created_at,id",
            (conversation_id,),
        ).fetchall()

    def task(self, actor, conversation_id, data):
        Tutor(PgTutorStore(self.db)).get(actor, conversation_id)
        r = self.db.execute(
            "SELECT revision,text,done FROM tutor.course_tasks "
            "WHERE conversation_id=%s AND id=%s FOR UPDATE",
            (conversation_id, data.id),
        ).fetchone()
        if r and (r["text"], r["done"], r["revision"]) == (
            data.text,
            data.done,
            data.expected_revision + 1,
        ):
            return {**r, "id": data.id}
        if (r["revision"] if r else 0) != data.expected_revision:
            raise BusinessError("stale_version", "清单已更新。")
        return self.db.execute(
            "INSERT INTO tutor.course_tasks(conversation_id,id,text,done) VALUES(%s,%s,%s,%s) "
            "ON CONFLICT(conversation_id,id) DO UPDATE SET text=excluded.text,done=excluded.done,"
            "revision=course_tasks.revision+1 "
            "RETURNING id,text,done,revision",
            (conversation_id, data.id, data.text, data.done),
        ).fetchone()


class TaskChange(Contract):
    id: UUID
    text: str = Field(min_length=1, max_length=500)
    done: bool
    expected_revision: int = Field(ge=0)


class CourseTask(Contract):
    id: UUID
    text: str
    done: bool
    revision: int
