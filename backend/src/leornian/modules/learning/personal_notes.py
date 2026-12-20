from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field

from leornian.shared_kernel.contracts import Contract
from leornian.shared_kernel.errors import BusinessError
from leornian.vendor.deeptutor.calendar_text import _fold, _text


class NoteDraft(Contract):
    title: str = Field(min_length=1, max_length=160)
    body: str = Field(max_length=100_000)
    expected_revision: int = Field(ge=0)


class StudyNote(Contract):
    id: UUID
    title: str
    body: str
    revision: int
    updated_at: datetime


class NoteProposal(Contract):
    id: UUID
    base_revision: int = Field(ge=1)
    start_offset: int = Field(ge=0)
    before_text: str = Field(min_length=1, max_length=20000)
    after_text: str = Field(max_length=20000)
    source_turn_id: UUID | None = None


class NoteSuggestionInput(Contract):
    id: UUID
    base_revision: int = Field(ge=1)
    start_offset: int = Field(ge=0)
    before_text: str = Field(min_length=1, max_length=6000)
    instruction: str = Field(default="", max_length=800)
    allow_external: Literal[True]


class NoteSuggestion(Contract):
    id: UUID
    base_revision: int
    start_offset: int
    state: Literal["queued", "dispatching", "ready", "stale", "failed", "unknown"]
    error_code: str | None


class StudySchedule(Contract):
    id: UUID
    title: str = Field(min_length=1, max_length=120)
    starts_local: datetime
    zone: str = Field(min_length=1, max_length=100)
    occurrences: int = Field(ge=1, le=52)


def occurrences(row):
    zone = ZoneInfo(row["zone"])
    for n in range(row["occurrences"]):
        local = row["starts_local"] + timedelta(weeks=n)
        start = local.replace(tzinfo=zone, fold=0).astimezone(UTC)
        if start.astimezone(zone).replace(tzinfo=None) == local:
            yield n, start


class PersonalNotes:
    def __init__(self, db):
        self.db = db

    def list(self, actor):
        return self.db.execute(
            "SELECT id,title,body,revision,updated_at FROM learning.personal_notes "
            "WHERE actor_id=%s ORDER BY updated_at DESC",
            (actor.id,),
        ).fetchall()

    def get(self, actor, note_id):
        row = self.db.execute(
            "SELECT id,title,body,revision,updated_at FROM learning.personal_notes "
            "WHERE actor_id=%s AND id=%s",
            (actor.id, note_id),
        ).fetchone()
        if not row:
            raise BusinessError("not_found", "找不到此笔记。")
        return row

    def proposals(self, actor, note_id):
        self.get(actor, note_id)
        return self.db.execute(
            "SELECT p.id,base_revision,start_offset,before_text,after_text,p.state,source_turn_id,"
            "EXISTS (SELECT 1 FROM learning.note_suggestion_requests r WHERE r.id=p.id "
            "AND r.note_id=p.note_id AND r.actor_id=p.actor_id AND r.state='ready') AS generated "
            "FROM learning.note_proposals p WHERE p.actor_id=%s AND p.note_id=%s "
            "ORDER BY base_revision,id",
            (actor.id, note_id),
        ).fetchall()

    def require_selection(self, actor, note_id, data):
        note = self.get(actor, note_id)
        if (
            note["revision"] != data.base_revision
            or note["body"][data.start_offset : data.start_offset + len(data.before_text)]
            != data.before_text
        ):
            raise BusinessError("stale_version", "原段已变更，请重新选择。")

    def propose(self, actor, note_id, data):
        self.require_selection(actor, note_id, data)
        self.db.execute(
            "INSERT INTO learning.note_proposals(actor_id,note_id,id,base_revision,"
            "start_offset,before_text,after_text,source_turn_id) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            (
                actor.id,
                note_id,
                data.id,
                data.base_revision,
                data.start_offset,
                data.before_text,
                data.after_text,
                data.source_turn_id,
            ),
        )
        row = next((x for x in self.proposals(actor, note_id) if x["id"] == data.id), None)
        if not row or any(row[k] != v for k, v in data.model_dump().items()):
            raise BusinessError("idempotency_conflict", "修改建议已用于另一段。")
        return row

    def decide(self, actor, note_id, proposal_id, accept):
        proposal = next((x for x in self.proposals(actor, note_id) if x["id"] == proposal_id), None)
        if not proposal:
            raise BusinessError("not_found", "找不到修改建议。")
        note = self.get(actor, note_id)
        target = "accepted" if accept else "rejected"
        if proposal["state"] == target:
            return note
        if proposal["state"] != "pending":
            raise BusinessError("stale_version", "建议已经裁决。")
        if accept:
            a, b = proposal["start_offset"], proposal["before_text"]
            if note["revision"] != proposal["base_revision"] or note["body"][a : a + len(b)] != b:
                raise BusinessError("stale_version", "原段已变更，请重新核对。")
            body = note["body"][:a] + proposal["after_text"] + note["body"][a + len(b) :]
            if len(body) > 100_000:
                raise BusinessError("precondition_failed", "接受后笔记将超过 10 万字。")
            note = self.save(
                actor,
                note_id,
                NoteDraft(
                    title=note["title"],
                    expected_revision=note["revision"],
                    body=body,
                ),
            )
        self.db.execute(
            "UPDATE learning.note_proposals SET state=%s WHERE actor_id=%s AND id=%s",
            (target, actor.id, proposal_id),
        )
        return note

    def save(self, actor, note_id, data):
        row = self.db.execute(
            "SELECT id,title,body,revision,updated_at FROM learning.personal_notes "
            "WHERE actor_id=%s AND id=%s FOR UPDATE",
            (actor.id, note_id),
        ).fetchone()
        if (
            row
            and row["revision"] == data.expected_revision + 1
            and (row["title"], row["body"]) == (data.title, data.body)
        ):
            return row
        if (row["revision"] if row else 0) != data.expected_revision:
            raise BusinessError("stale_version", "笔记已有新版本，请对照后再保存。")
        return self.db.execute(
            "INSERT INTO learning.personal_notes(actor_id,id,title,body,revision) "
            "VALUES(%s,%s,%s,%s,1) ON CONFLICT(actor_id,id) DO UPDATE SET "
            "title=excluded.title,body=excluded.body,revision=personal_notes.revision+1,"
            "updated_at=now() "
            "RETURNING id,title,body,revision,updated_at",
            (actor.id, note_id, data.title, data.body),
        ).fetchone()

    def calendar(self, actor):
        def stamp(t):
            return t.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")

        lines = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//Leornian//Reviews//ZH",
            "CALSCALE:GREGORIAN",
        ]
        cards = self.db.execute(
            "SELECT id,prompt,next_due_at FROM learning.review_cards WHERE actor_id=%s "
            "AND status='scheduled' ORDER BY next_due_at,id",
            (actor.id,),
        )

        def event(uid, start, title, desc):
            lines.extend(
                [
                    "BEGIN:VEVENT",
                    f"UID:{uid}@leornian",
                    "DTSTAMP:" + stamp(datetime.now(UTC)),
                    "DTSTART:" + stamp(start),
                    _text("SUMMARY", title),
                    _text("DESCRIPTION", desc),
                    "END:VEVENT",
                ]
            )

        for c in cards:
            event(c["id"], c["next_due_at"], "编程复习", c["prompt"] or "复习已完成的学习节点")
        for r in self.schedule(actor):
            for n, start in occurrences(r):
                event(f"{r['id']}-{n}", start, r["title"], "个人学习安排")
        return "\r\n".join(_fold(line) for line in [*lines, "END:VCALENDAR"]) + "\r\n"

    def daily(self, actor, zone):
        rows = self.db.execute(
            "SELECT (next_due_at AT TIME ZONE %s)::date AS day,"
            "'计划复习' AS kind,count(*) AS total "
            "FROM learning.review_cards WHERE actor_id=%s AND status='scheduled' GROUP BY day "
            "UNION ALL SELECT (reviewed_at AT TIME ZONE %s)::date,'已复习',count(*) "
            "FROM learning.review_logs WHERE actor_id=%s GROUP BY 1 "
            "UNION ALL SELECT (completed_at AT TIME ZONE %s)::date,'正式通过节点',count(*) "
            "FROM learning.node_progress WHERE actor_id=%s AND completed_at IS NOT NULL GROUP BY 1",
            (zone, actor.id, zone, actor.id, zone, actor.id),
        ).fetchall()
        planned = {}
        for r in self.schedule(actor):
            for _, start in occurrences(r):
                day = start.astimezone(ZoneInfo(zone)).date()
                planned[day] = planned.get(day, 0) + 1
        return rows + [dict(day=day, kind="计划学习", total=n) for day, n in planned.items()]

    def schedule(self, actor):
        return self.db.execute(
            "SELECT id,title,starts_local,zone,occurrences FROM learning.personal_schedule "
            "WHERE actor_id=%s ORDER BY starts_local,id",
            (actor.id,),
        ).fetchall()

    def schedule_entry(self, actor, data):
        try:
            if data.starts_local.tzinfo or not list(
                occurrences({**data.model_dump(), "occurrences": 1})
            ):
                raise ValueError
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise BusinessError("invalid_request", "请选择在该时区存在的本地时间。") from exc
        self.db.execute(
            "INSERT INTO learning.personal_schedule"
            "(actor_id,id,title,starts_local,zone,occurrences) "
            "VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            (actor.id, data.id, data.title, data.starts_local, data.zone, data.occurrences),
        )
        row = next(r for r in self.schedule(actor) if r["id"] == data.id)
        if row != data.model_dump():
            raise BusinessError("idempotency_conflict", "日程已被修改。")
        return row

    def remove_schedule(self, actor, key):
        self.db.execute(
            "DELETE FROM learning.personal_schedule WHERE actor_id=%s AND id=%s", (actor.id, key)
        )
