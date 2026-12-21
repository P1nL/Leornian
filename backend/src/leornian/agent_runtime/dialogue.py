"""Durable admissions for streaming turns whose message body lives in the workspace."""

from dataclasses import dataclass
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from leornian.agent_runtime.repository import Runs
from leornian.platform.database import Database
from leornian.shared_kernel.errors import BusinessError


@dataclass(frozen=True)
class DialogueTurn:
    database: Database
    id: UUID

    @classmethod
    def start(cls, database, principal, session, turn, surface):
        with database.transaction() as connection:
            row = connection.execute(
                "INSERT INTO runtime.dialogue_turns "
                "(id,principal,session_key,turn_key,surface,status) "
                "VALUES (%s,%s,%s,%s,%s,'running') "
                "ON CONFLICT (principal,session_key,turn_key) DO NOTHING RETURNING id",
                (uuid4(), principal, session, turn, surface),
            ).fetchone()
            if not row:
                raise BusinessError(
                    "idempotency_conflict", "该回合已有执行记录，请重新读取原会话。",
                )
            return cls(database, row["id"])

    @staticmethod
    def running(database, principal):
        with database.transaction(snapshot=True) as connection:
            return connection.execute(
                "SELECT id,session_key,turn_key FROM runtime.dialogue_turns "
                "WHERE principal=%s AND status='running'", (principal,),
            ).fetchall()

    @staticmethod
    def ordinary_sessions(connection, principal, owner, sessions):
        rows = connection.execute(
            "SELECT t.session_key FROM runtime.dialogue_turns t "
            "JOIN runtime.external_calls c ON c.dialogue_id=t.id "
            "WHERE t.principal=%s AND t.session_key=ANY(%s::text[]) "
            "AND t.status='succeeded' AND c.status='result_recorded' "
            "GROUP BY t.session_key HAVING bool_and(t.surface='chat' "
            "AND (c.context_manifest->>'work_actor_id') IS NOT DISTINCT FROM %s "
            "AND NOT (c.context_manifest ? 'work_id'))",
            (principal, list(sessions), str(owner)),
        )
        return {r["session_key"] for r in rows}

    @staticmethod
    def latest(database, principal, session):
        with database.transaction(snapshot=True) as connection:
            return connection.execute(
                "SELECT id,status,created_at < now()-interval '90 seconds' AS expired "
                "FROM runtime.dialogue_turns WHERE principal=%s AND session_key=%s "
                "ORDER BY created_at DESC LIMIT 1", (principal, session),
            ).fetchone()

    def record_receipt(self, call_id, receipt):
        with self.database.transaction() as connection:
            Runs(connection).record(call_id, receipt, unknown=receipt is None)

    def dispatch(self, provider, model, tools, effort, *, check_context=None):
        with self.database.transaction() as connection:
            row = connection.execute(
                "SELECT status FROM runtime.dialogue_turns WHERE id=%s FOR UPDATE", (self.id,),
            ).fetchone()
            last = connection.execute(
                "SELECT step, status FROM runtime.external_calls WHERE dialogue_id=%s "
                "ORDER BY step DESC LIMIT 1", (self.id,),
            ).fetchone()
            if row["status"] != "running" or last and last["status"] not in {
                "result_recorded", "failed_known",
            }:
                raise BusinessError("unknown_unresolved", "上一请求的结果仍需核对。")
            context = check_context(connection) if check_context else {}
            call_id = uuid4()
            connection.execute(
                "INSERT INTO runtime.external_calls "
                "(id,dialogue_id,step,status,endpoint,request,policy_snapshot,context_manifest) "
                "VALUES (%s,%s,%s,'prepared',%s,%s,%s,%s)",
                (call_id, self.id, last["step"] + 1 if last else 1, provider,
                 Jsonb({"model": model, "content_purged": True}),
                 Jsonb({"stage": "dialogue.v1", "reasoning_effort": effort}),
                 Jsonb({"available_tools": tools, **(context or {})})),
            )
            if not Runs(connection).dispatch(call_id):
                raise BusinessError("stale_version", "当前回合已停止。")
            return call_id

    @staticmethod
    def source_context(connection, principal, session, turn_id):
        row = connection.execute(
            "SELECT c.context_manifest FROM runtime.external_calls c "
            "JOIN runtime.dialogue_turns t ON t.id=c.dialogue_id "
            "WHERE t.id=%s AND t.session_key=%s AND t.principal=%s "
            "AND t.status='succeeded' AND c.status='result_recorded' "
            "ORDER BY c.step DESC LIMIT 1", (turn_id, session, principal),
        ).fetchone()
        if not row:
            raise BusinessError("not_found", "未找到已交付的原文引用。")
        return row["context_manifest"]

    def complete(self, call_id, usage, finish_reason, duration):
        # A decoded stream supplies a completion and usage, but not necessarily its HTTP status.
        with self.database.transaction() as connection:
            connection.execute(
                "UPDATE runtime.external_calls SET status='result_recorded', recorded_at=now(), "
                "usage=%s,finish_reason=%s,model_timing=%s "
                "WHERE id=%s AND dialogue_id=%s AND status IN ('dispatching','unknown')",
                (Jsonb(usage) if usage else None, finish_reason,
                 Jsonb({"duration_seconds": duration}), call_id, self.id),
            )

    def reject(self, call_id, status_code):
        with self.database.transaction() as connection:
            if isinstance(status_code, int) and 400 <= status_code < 500:
                connection.execute(
                    "UPDATE runtime.external_calls SET status='failed_known', recorded_at=now(), "
                    "http_status=%s WHERE id=%s AND dialogue_id=%s AND status='dispatching'",
                    (status_code, call_id, self.id),
                )
            else:
                Runs(connection).record(call_id, unknown=True)

    def finish(self, status, *, close_operations=None):
        with self.database.transaction() as connection:
            active = connection.execute(
                "SELECT id,session_key,turn_key FROM runtime.dialogue_turns "
                "WHERE id=%s AND status='running' FOR UPDATE",
                (self.id,),
            ).fetchone()
            if not active:
                return
            last = connection.execute(
                "SELECT context_manifest->>'work_actor_id' AS actor_id "
                "FROM runtime.external_calls WHERE dialogue_id=%s ORDER BY step DESC LIMIT 1",
                (self.id,),
            ).fetchone()
            actor = UUID(last["actor_id"]) if last and last["actor_id"] else None
            if status in {"cancelled", "paused"} and connection.execute(
                "SELECT 1 FROM runtime.user_waits WHERE session_key=%s AND turn_key=%s "
                "AND (%s::uuid IS NULL OR actor_id=%s) "
                "AND status='suspended' AND request->>'owner_released'='true'",
                (active["session_key"], active["turn_key"], actor, actor),
            ).fetchone():
                return
            if actor and close_operations:
                close_operations(connection, actor, active["session_key"], active["turn_key"])
            connection.execute(
                "UPDATE runtime.user_waits SET status='cancelled',request=request-'continuation' "
                "WHERE session_key=%s AND turn_key=%s "
                "AND (%s::uuid IS NULL OR actor_id=%s) "
                "AND status IN ('waiting','suspended','answered')",
                (active["session_key"], active["turn_key"], actor, actor),
            )
            connection.execute(
                "UPDATE runtime.external_calls SET status='unknown',error_code='transport_unknown' "
                "WHERE dialogue_id=%s AND status='dispatching'", (self.id,),
            )
            connection.execute(
                "UPDATE runtime.dialogue_turns SET completed_at=now(),status=CASE WHEN EXISTS "
                "(SELECT 1 FROM runtime.external_calls WHERE dialogue_id=%s AND status='unknown') "
                "THEN 'blocked_unknown' ELSE %s END WHERE id=%s AND status='running'",
                (self.id, status, self.id),
            )
