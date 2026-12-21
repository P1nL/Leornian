"""Local effects have their own receipts, independent of model request receipts."""

from datetime import datetime
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb
from pydantic import Field, model_validator

from leornian.shared_kernel.contracts import Contract
from leornian.shared_kernel.errors import BusinessError


class WorkAction(Contract):
    action: Literal[
        "open", "create", "tree", "read", "search", "edit", "write", "undo",
        "git_status", "git_diff", "git_history", "git_init", "git_commit", "terminal",
        "git_branches", "git_new_branch", "git_remote_branches",
    ]
    path: str = Field(default="", max_length=2048)
    text: str = Field(default="", max_length=100_000)
    original: str = Field(default="", max_length=100_000)
    paths: list[str] = Field(default_factory=list, max_length=128)
    offset: int = Field(default=0, ge=0)
    timeout: int = Field(default=120, ge=1, le=3600)
    network: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def valid(self):
        if self.action in {"create", "read", "edit", "write"} and not self.path:
            raise ValueError("A path is required")
        if self.action == "edit" and not self.original:
            raise ValueError("Select the exact original text")
        if self.action in {"terminal", "search", "git_commit", "undo"} and not self.text.strip():
            raise ValueError("Missing command, search text, commit message or edit id")
        if self.action == "git_commit" and (not self.paths or len(self.text) > 4096):
            raise ValueError("Specify the files and a commit message")
        if self.action in {"git_new_branch", "git_remote_branches"} and not self.path:
            raise ValueError("Specify the new branch or existing remote name")
        if self.action == "terminal" and self.paths:
            if len(self.paths) > 4 or len(set(self.paths)) != len(self.paths):
                raise ValueError("Select up to four distinct input directories")
            for raw in self.paths:
                path = Path(raw)
                if (not path.is_absolute() or path == Path(path.anchor)
                        or ".." in path.parts or raw.startswith(("//", "\\\\"))):
                    raise ValueError("Use absolute local directory paths")
        if self.network and self.action != "terminal":
            raise ValueError("Only terminal commands can request network access")
        if "\0" in self.text + self.path + self.original + "".join(self.paths):
            raise ValueError("Expected plain text")
        return self


class WorkGrant(Contract):
    id: UUID
    capability: str
    target: str
    lifetime: Literal["session", "work"]


class WorkReceipt(Contract):
    id: UUID
    work_id: UUID | None
    operation: str
    status: str
    cancel_requested: bool
    started_at: datetime | None
    finished_at: datetime | None
    result: dict | None
    approval_seconds: float | None = Field(default=None, ge=0)


class WorkOperations:
    def __init__(self, conn, actor_id):
        self.db = conn
        self.actor = actor_id

    def opened_here(self, work_id, session, generation):
        return self.db.execute(
            "SELECT 1 FROM execution.work_operations WHERE actor_id=%s AND session_key=%s "
            "AND generation=%s AND operation IN ('open','create') AND status='completed' "
            "AND result->>'work_id'=%s LIMIT 1",
            (self.actor, session, generation, str(work_id)),
        ).fetchone() is not None

    def course_activity(self, plan_id, revision):
        """Return only scoped outcomes. Commands, paths and output stay on the device."""
        return self.db.execute(
            "SELECT id AS receipt_id,finished_at AS occurred_at,work_id,operation,status,"
            "scope->'course'->>'node_key' AS node_key,result->'exit_code' AS exit_code,"
            "scope->>'permission' IS NOT NULL AS requested_approval "
            "FROM execution.work_operations WHERE actor_id=%s AND finished_at IS NOT NULL "
            "AND scope->'course'->>'plan_id'=%s AND scope->'course'->>'plan_revision'=%s "
            "AND operation IN ('edit','write','undo','terminal','git_commit')",
            (self.actor, str(plan_id), str(revision)),
        ).fetchall()

    def recover_terminal_turn(self, session, turn):
        """A terminal chat cannot supply a missing process exit or authorize another run."""
        self.db.execute(
            "UPDATE execution.work_operations SET finished_at=now(),"
            "status=CASE WHEN status='running' THEN 'unknown' ELSE 'cancelled' END,"
            "result=CASE WHEN status='running' THEN "
            """'{"outcome":"unknown","message":"执行中断，请核对实际结果。"}'::jsonb """
            """ELSE '{"outcome":"cancelled"}'::jsonb END """
            "WHERE actor_id=%s AND session_key=%s AND turn_key=%s "
            "AND status IN ('running','pending')",
            (self.actor, session, turn),
        )

    def ensure_known(self, work_id, action):
        if self.db.execute(
            "SELECT 1 FROM execution.work_operations WHERE actor_id=%s "
            "AND work_id IS NOT DISTINCT FROM %s AND status IN ('running','unknown') "
            "AND request=%s LIMIT 1",
            (self.actor, work_id, Jsonb(action.model_dump(mode="json", exclude_defaults=True))),
        ).fetchone():
            raise BusinessError("unknown_unresolved", "该操作已有执行记录，请先核对原结果。")

    def grants(self, work_id, generation):
        rows = self.db.execute(
            "SELECT id,capability,target,CASE WHEN generation IS NULL THEN 'work' "
            "ELSE 'session' END AS lifetime FROM execution.work_grants "
            "WHERE actor_id=%s AND work_id=%s AND (generation IS NULL OR generation=%s) "
            "ORDER BY created_at", (self.actor, work_id, generation),
        )
        return [WorkGrant(**row) for row in rows]

    def grant(self, work_id, generation, capability, target, *, inputs=None):
        self.db.execute(
            "INSERT INTO execution.work_grants"
            "(id,actor_id,work_id,generation,capability,target,input_roots) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            (uuid4(), self.actor, work_id, generation, capability, target, Jsonb(inputs or {})),
        )

    def input_grant(self, work_id, generation, permission):
        row = self.db.execute(
            "SELECT input_roots FROM execution.work_grants "
            "WHERE actor_id=%s AND work_id=%s AND (generation IS NULL OR generation=%s) "
            "AND capability=%s AND target=%s ORDER BY generation NULLS LAST LIMIT 1",
            (self.actor, work_id, generation, *permission),
        ).fetchone()
        return row["input_roots"] if row else None

    def revoke(self, work_id, grant_id):
        self.db.execute(
            "DELETE FROM execution.work_grants WHERE actor_id=%s AND work_id=%s AND id=%s",
            (self.actor, work_id, grant_id),
        )

    def find(self, work_id, generation, session, turn, call, action):
        row = self.db.execute(
            "SELECT * FROM execution.work_operations WHERE actor_id=%s AND session_key=%s "
            "AND turn_key=%s AND call_key=%s FOR UPDATE",
            (self.actor, session, turn, call),
        ).fetchone()
        if row and (
            row["generation"] != generation or row["work_id"] != work_id
            or row["request"] != action.model_dump(mode="json", exclude_defaults=True)
        ):
            raise BusinessError("idempotency_conflict", "原操作内容或协作对象已变化。")
        return row

    def prepare(self, work_id, generation, session, turn, call, action, scope):
        request = action.model_dump(mode="json", exclude_defaults=True)
        row = self.db.execute(
            "INSERT INTO execution.work_operations(id,actor_id,work_id,generation,session_key,"
            "turn_key,call_key,operation,request,scope,status) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'pending') ON CONFLICT DO NOTHING RETURNING *",
            (uuid4(), self.actor, work_id, generation, session, turn, call, action.action,
             Jsonb(request), Jsonb(scope)),
        ).fetchone()
        return row or self.find(work_id, generation, session, turn, call, action)

    def get(self, operation, *, lock=False):
        row = self.db.execute(
            "SELECT * FROM execution.work_operations WHERE actor_id=%s AND id=%s"
            + (" FOR UPDATE" if lock else ""), (self.actor, operation),
        ).fetchone()
        if not row:
            raise BusinessError("not_found", "未找到原来这次操作。")
        return row

    def claim(self, operation, scope):
        if not self.db.execute(
            "UPDATE execution.work_operations SET status='running',started_at=now(),scope=%s "
            "WHERE actor_id=%s AND id=%s AND status='pending' AND NOT cancel_requested",
            (Jsonb(scope), self.actor, operation),
        ).rowcount:
            raise BusinessError("unknown_unresolved", "原操作已派发，请核对执行结果。")

    def pick(self, operation, location):
        if not self.db.execute(
            "UPDATE execution.work_operations "
            "SET scope=jsonb_set(scope,'{selected_location}',%s) "
            "WHERE id=%s AND actor_id=%s AND status='pending' AND operation='open' "
            "AND coalesce(request->>'path','')='' AND NOT cancel_requested "
            "AND (NOT scope ? 'selected_location' OR scope->'selected_location'=%s)",
            (Jsonb(location), operation, self.actor, Jsonb(location)),
        ).rowcount:
            raise BusinessError("stale_version", "原选择已处理或已变化，请核对当前消息。")

    def finish(self, operation, status, result):
        if not self.db.execute(
            "UPDATE execution.work_operations SET status=%s,result=%s,finished_at=now() "
            "WHERE actor_id=%s AND id=%s AND status IN ('pending','running')",
            (status, Jsonb(result), self.actor, operation),
        ).rowcount:
            raise BusinessError("stale_version", "该操作已经结束。")

    def cancel(self, operation):
        self.db.execute(
            "UPDATE execution.work_operations SET cancel_requested=true,"
            "finished_at=CASE WHEN status='pending' THEN now() ELSE finished_at END,"
            "status=CASE WHEN status='pending' THEN 'cancelled' ELSE status END "
            "WHERE actor_id=%s AND id=%s AND status IN ('pending','running')",
            (self.actor, operation),
        )

    def receipt(self, operation):
        row = self.get(operation)
        return WorkReceipt(**{name: row[name] for name in WorkReceipt.model_fields if name in row})
