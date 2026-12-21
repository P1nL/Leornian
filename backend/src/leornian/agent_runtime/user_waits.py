"""Persist a user decision before presenting it in the current assistant message."""

import asyncio
from dataclasses import dataclass
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from leornian.agent_runtime.collaboration import Collaboration
from leornian.platform.database import Database
from leornian.shared_kernel.errors import BusinessError


@dataclass(frozen=True)
class UserWait:
    database: Database
    actor_id: UUID
    session: str
    turn: str
    call: str

    @staticmethod
    def recoverable(database, actor_id, principal):
        """Only a completed model step awaiting a learner can be continued."""
        with database.transaction(snapshot=True) as connection:
            return connection.execute(
                "SELECT w.*,d.id AS dialogue_id FROM runtime.user_waits w "
                "JOIN runtime.collaboration_sessions s ON s.actor_id=w.actor_id "
                "AND s.session_key=w.session_key AND s.generation=w.generation "
                "JOIN runtime.dialogue_turns d ON d.session_key=w.session_key "
                "AND d.turn_key=w.turn_key AND d.principal=%s AND d.status='running' "
                "JOIN LATERAL (SELECT status FROM runtime.external_calls WHERE dialogue_id=d.id "
                "ORDER BY step DESC LIMIT 1) c ON c.status='result_recorded' "
                "WHERE w.actor_id=%s AND (w.status IN ('waiting','suspended') "
                "OR (w.kind='approval' AND w.status='answered')) "
                "AND w.request ? 'continuation'", (principal, actor_id),
            ).fetchall()

    def pending(self):
        with self.database.transaction() as connection:
            return self.current(connection)

    @staticmethod
    def approval_seconds(connection, actor_id, operation_id):
        row = connection.execute(
            "SELECT extract(epoch FROM answered_at-created_at) AS seconds "
            "FROM runtime.user_waits WHERE actor_id=%s AND kind='approval' "
            "AND request->>'operation'=%s", (actor_id, str(operation_id)),
        ).fetchone()
        if not row:
            return 0.0
        return float(row["seconds"]) if row["seconds"] is not None else None

    def start(self, message: str, kind: str, request: dict):
        with self.database.transaction() as connection:
            current = Collaboration(connection, self.actor_id).get(
                self.session, "chat", create=True, lock=True,
            )
            row = connection.execute(
                "INSERT INTO runtime.user_waits "
                "(id,actor_id,session_key,generation,turn_key,message_key,tool_call_id,kind,"
                "request,status) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'waiting') "
                "ON CONFLICT (actor_id,session_key,turn_key,tool_call_id) DO NOTHING "
                "RETURNING *",
                (uuid4(), self.actor_id, self.session, current.generation, self.turn,
                 message, self.call, kind, Jsonb(request)),
            ).fetchone()
            if row is None:
                row = self.current(connection)
                if row["status"] == "resolved":
                    request = dict(request)
                    request.pop("continuation", None)
                recorded = dict(row["request"])
                recorded.pop("owner_released", None)
                if (recorded != request or row["message_key"] != message
                        or row["kind"] != kind):
                    raise BusinessError("idempotency_conflict", "原请求的操作范围已变化。")
            return row

    def current(self, connection):
        row = connection.execute(
            "SELECT w.* FROM runtime.user_waits w JOIN runtime.collaboration_sessions s "
            "ON s.actor_id=w.actor_id AND s.session_key=w.session_key "
            "AND s.generation=w.generation WHERE w.actor_id=%s AND w.session_key=%s "
            "AND w.turn_key=%s AND w.tool_call_id=%s FOR UPDATE OF w",
            (self.actor_id, self.session, self.turn, self.call),
        ).fetchone()
        if not row or row["status"] in {"cancelled", "superseded"}:
            raise BusinessError("resume_not_allowed", "原协作已结束，请查看当前作品。")
        return row

    def suspend(self, *, shutdown=False):
        with self.database.transaction() as connection:
            row = self.current(connection)
            return connection.execute(
                "UPDATE runtime.user_waits SET status='suspended',"
                "request=jsonb_set(request,'{owner_released}',to_jsonb(%s::boolean)) "
                "WHERE id=%s AND status IN ('waiting','suspended')", (shutdown, row["id"]),
            ).rowcount == 1

    def answer(self, answer: dict):
        with self.database.transaction() as connection:
            row = self.current(connection)
            if row["answer"] is not None:
                if row["answer"] != answer:
                    raise BusinessError("idempotency_conflict", "此请求已经收到决定。")
                return row
            return connection.execute(
                "UPDATE runtime.user_waits SET status='answered',answer=%s,answered_at=now() "
                "WHERE id=%s RETURNING *", (Jsonb(answer), row["id"]),
            ).fetchone()

    def resolve(self, result: dict):
        with self.database.transaction() as connection:
            row = self.current(connection)
            if row["status"] == "resolved":
                return row["result"]
            if row["status"] != "answered":
                raise BusinessError("precondition_failed", "请先完成当前选择。")
            connection.execute(
                "UPDATE runtime.user_waits SET status='resolved',result=%s,"
                "request=request-'continuation' WHERE id=%s",
                (Jsonb(result), row["id"]),
            )
            return result

    async def receive(self, row, waiter, *, seconds=180):
        """One in-memory notification while connected, no database or model polling."""
        if row["answer"] is not None:
            return row["answer"]
        waiting = asyncio.ensure_future(waiter())
        try:
            if row["status"] == "waiting":
                done, _ = await asyncio.wait({waiting}, timeout=seconds)
                if not done:
                    await asyncio.to_thread(self.suspend)
            raw = await waiting
            if raw is None:
                return None
            answer = raw if isinstance(raw, dict) else {"text": str(raw)}
            recorded = await asyncio.to_thread(self.answer, answer)
            return recorded["answer"]
        finally:
            if not waiting.done():
                waiting.cancel()
                await asyncio.gather(waiting, return_exceptions=True)
