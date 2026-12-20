"""Learner-owned practice. Imported answers never enter formal assessment records."""

import base64
import binascii
import zipfile
from datetime import datetime
from uuid import UUID

from psycopg.types.json import Jsonb
from pydantic import Field

from leornian.shared_kernel.contracts import Contract
from leornian.shared_kernel.errors import BusinessError
from leornian.vendor.deeptutor.practice_answers import check_answer
from leornian.vendor.deeptutor.practice_import import MAX_BYTES, preview


class ImportFile(Contract):
    filename: str = Field(min_length=1, max_length=255)
    content_base64: str = Field(min_length=4, max_length=(MAX_BYTES + 2) // 3 * 4)


class PersonalItem(Contract):
    question_id: str
    question: str
    question_type: str
    correct_answer: str
    options: dict[str, str]
    explanation: str = ""
    tags: list[str] = Field(default_factory=list)
    difficulty: str = ""
    user_answer: str = ""


class ImportProblem(Contract):
    row: int
    message: str


class ImportPreview(Contract):
    questions: list[PersonalItem]
    errors: list[ImportProblem]


class PracticeResponse(Contract):
    command_id: UUID
    answer: str = Field(min_length=1, max_length=20000)


class PracticeReceipt(Contract):
    command_id: UUID
    question_id: str
    answer: str
    correct: bool | None
    answered_at: datetime


class PersonalRecord(Contract):
    item: PersonalItem
    sources: list[str]
    favorite: bool
    attempts: int
    wrong: int
    first_correct: bool | None
    latest_correct: bool | None
    last_at: datetime | None


class PersonalPractice:
    def __init__(self, db):
        self.db = db

    @staticmethod
    def parse(data):
        try:
            raw = base64.b64decode(data.content_base64, validate=True)
            parsed = preview(raw, data.filename)
            return ImportPreview.model_validate(parsed)
        except (ValueError, KeyError, OSError, zipfile.BadZipFile, binascii.Error) as exc:
            raise BusinessError("invalid_request", "题目文件无法读取：" + str(exc)[:180]) from exc

    def save(self, actor, parsed, filename):
        if parsed.errors:
            raise BusinessError("precondition_failed", "请先修正预览中标出的行，再导入。")
        for item in parsed.questions:
            row = item.model_dump()
            self.db.execute(
                "INSERT INTO assessment.personal_questions(actor_id,question_id,question) "
                "VALUES (%s,%s,%s) ON CONFLICT (actor_id,question_id) DO NOTHING",
                (actor.id, row["question_id"], Jsonb(row)),
            )
            self.db.execute(
                "INSERT INTO assessment.personal_question_sources(actor_id,question_id,filename) "
                "VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                (actor.id, row["question_id"], filename),
            )
        return parsed

    def records(
        self, actor, *, offset=0, limit=100, wrong=False, favorites=False, tag="", source=""
    ):
        rows = self.db.execute(
            "SELECT q.question AS item,q.favorite,count(a.command_id) AS attempts,"
            "count(*) FILTER(WHERE a.correct IS FALSE) AS wrong,"
            "ARRAY(SELECT s.filename FROM assessment.personal_question_sources s "
            "WHERE (s.actor_id,s.question_id)=(q.actor_id,q.question_id) ORDER BY s.filename) "
            "AS sources,"
            "(array_agg(a.correct ORDER BY a.answered_at,a.command_id))[1] AS first_correct,"
            "(array_agg(a.correct ORDER BY a.answered_at DESC,a.command_id DESC))[1] "
            "AS latest_correct,"
            "max(a.answered_at) AS last_at FROM assessment.personal_questions q "
            "LEFT JOIN assessment.personal_answers a USING(actor_id,question_id) "
            "WHERE q.actor_id=%s AND (NOT %s OR q.favorite) "
            "AND (%s='' OR (q.question->'tags') ? %s) AND (%s='' OR EXISTS ("
            "SELECT 1 FROM assessment.personal_question_sources s WHERE s.filename=%s "
            "AND (s.actor_id,s.question_id)=(q.actor_id,q.question_id))) "
            "GROUP BY q.actor_id,q.question_id "
            "HAVING NOT %s OR bool_or(a.correct IS FALSE) "
            "ORDER BY q.imported_at DESC,q.question_id "
            "LIMIT %s OFFSET %s",
            (actor.id, favorites, tag, tag, source, source, wrong, limit, offset),
        ).fetchall()
        return [PersonalRecord(**r) for r in rows]

    def daily(self, actor, zone):
        return self.db.execute(
            "SELECT (answered_at AT TIME ZONE %s)::date AS day,"
            "'个人练习' AS kind,count(*) AS total "
            "FROM assessment.personal_answers WHERE actor_id=%s GROUP BY day "
            "UNION ALL SELECT (answered_at AT TIME ZONE %s)::date,'个人错题',count(*) "
            "FROM assessment.personal_answers WHERE actor_id=%s AND correct IS FALSE GROUP BY 1",
            (zone, actor.id, zone, actor.id),
        ).fetchall()

    def answer(self, actor, question_id, data):
        row = self.db.execute(
            "SELECT question FROM assessment.personal_questions "
            "WHERE actor_id=%s AND question_id=%s",
            (actor.id, question_id),
        ).fetchone()
        if not row:
            raise BusinessError("not_found", "没有这道个人练习。")
        question = row["question"]
        if question["question_type"] == "true_false":
            answer = {"是": "T", "对": "T", "正确": "T", "否": "F", "错": "F", "错误": "F"}.get(
                data.answer.strip(), data.answer
            )
        else:
            answer = data.answer
        result = check_answer(question, answer)
        self.db.execute(
            "INSERT INTO assessment.personal_answers"
            "(actor_id,command_id,question_id,answer,correct)"
            " VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            (actor.id, data.command_id, question_id, data.answer, result),
        )
        receipt = self.receipt(actor, data.command_id)
        if receipt.question_id != question_id or receipt.answer != data.answer:
            raise BusinessError("idempotency_conflict", "这次提交已经用于另一份答案。")
        return receipt

    def receipt(self, actor, command_id):
        row = self.db.execute(
            "SELECT command_id,question_id,answer,correct,answered_at "
            "FROM assessment.personal_answers "
            "WHERE actor_id=%s AND command_id=%s",
            (actor.id, command_id),
        ).fetchone()
        if not row:
            raise BusinessError("not_found", "没有这次作答回执。")
        return PracticeReceipt(**row)

    def favorite(self, actor, question_id, value):
        changed = self.db.execute(
            "UPDATE assessment.personal_questions SET favorite=%s "
            "WHERE actor_id=%s AND question_id=%s",
            (value, actor.id, question_id),
        )
        if not changed.rowcount:
            raise BusinessError("not_found", "没有这道个人练习。")

    def cards(self, actor):
        rows = self.db.execute(
            "SELECT question_id,question FROM assessment.personal_questions WHERE actor_id=%s "
            "ORDER BY question_id",
            (actor.id,),
        ).fetchall()
        for row in rows:
            q = row["question"]
            prompt = "\n\n".join([q["question"], *(f"{k}. {v}" for k, v in q["options"].items())])
            yield {
                "front": prompt,
                "back": q["correct_answer"] + "\n\n" + q["explanation"],
                "card_id": row["question_id"],
                "page_title": "个人练习",
            }
