"""Resolve dialogue preferences without turning a teaching choice into execution rights."""

from typing import Annotated, Literal
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb
from pydantic import Field, model_validator

from leornian.shared_kernel.contracts import Contract
from leornian.shared_kernel.errors import BusinessError

Mode = Literal["guide", "co_create", "direct"]
Approval = Literal["ask", "existing"]
Access = Literal["read", "work", "extended"]
Surface = Literal["chat", "course", "work", "course_work", "reading", "notes"]
SessionKey = Annotated[str, Field(min_length=1, max_length=256)]

DEFAULT_MODE: dict[Surface, Mode] = {
    "chat": "direct", "course": "guide", "work": "direct",
    "course_work": "co_create", "reading": "direct", "notes": "direct",
}


class CollaborationDefaults(Contract):
    approval: Approval = "ask"
    access: Access = "work"
    revision: int = 0


class CollaborationState(CollaborationDefaults):
    mode: Mode
    defaults_revision: int
    generation: UUID | None = None


class CollaborationUpdate(Contract):
    expected_revision: int = Field(ge=0)
    defaults_revision: int = Field(ge=0)
    generation: UUID | None = None
    mode: Mode | None = None
    approval: Approval | None = None
    access: Access | None = None


class WorkSelection(Contract):
    start_offset: int = Field(ge=0)
    before_text: str = Field(min_length=1, max_length=32_768)


class WorkContext(Contract):
    work_id: UUID
    path: str | None = Field(default=None, max_length=2048)
    selection: WorkSelection | None = None
    revision: str | None = Field(default=None, max_length=160)
    plan_id: UUID | None = None
    plan_revision: int | None = Field(default=None, ge=1, strict=True)
    node_key: str | None = Field(default=None, min_length=1, max_length=256)

    @model_validator(mode="after")
    def validate_course_scope(self):
        # Older clients supplied only a plan. Never infer the node from a later link.
        if self.node_key is not None or self.plan_revision is not None:
            if not self.plan_id or not self.plan_revision or not self.node_key:
                raise ValueError("A lesson reference needs the plan, revision and node.")
        return self


class Collaboration:
    def __init__(self, connection, actor_id: UUID):
        self.connection = connection
        self.actor_id = actor_id

    def defaults(self) -> CollaborationDefaults:
        row = self.connection.execute(
            "SELECT approval,access,revision FROM runtime.collaboration_defaults "
            "WHERE actor_id=%s", (self.actor_id,),
        ).fetchone()
        return CollaborationDefaults(**(row or {}))

    def save_defaults(self, data: CollaborationDefaults) -> CollaborationDefaults:
        row = self.connection.execute(
            "INSERT INTO runtime.collaboration_defaults AS d(actor_id,approval,access) "
            "SELECT %s,%s,%s WHERE %s=0 OR EXISTS (SELECT FROM runtime.collaboration_defaults "
            "WHERE actor_id=%s AND revision=%s) "
            "ON CONFLICT (actor_id) DO UPDATE SET approval=excluded.approval,"
            "access=excluded.access,revision=d.revision+1 WHERE d.revision=%s "
            "RETURNING approval,access,revision",
            (self.actor_id, data.approval, data.access, data.revision, self.actor_id,
             data.revision, data.revision),
        ).fetchone()
        if not row:
            raise BusinessError("stale_version", "默认权限已更新，请重新查看。")
        return CollaborationDefaults(**row)

    def get(self, session: str, surface: Surface, *, create=False, lock=False):
        if create:
            self.connection.execute(
                "INSERT INTO runtime.collaboration_sessions(actor_id,session_key,generation) "
                "VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (self.actor_id, session, uuid4()),
            )
        row = self.connection.execute(
            "SELECT * FROM runtime.collaboration_sessions WHERE actor_id=%s AND session_key=%s"
            + (" FOR UPDATE" if lock else ""), (self.actor_id, session),
        ).fetchone() or {}
        defaults = self.defaults()
        return CollaborationState(
            mode=row.get("mode") or DEFAULT_MODE[surface],
            approval=row.get("approval") or defaults.approval,
            access=row.get("access") or defaults.access,
            defaults_revision=defaults.revision, revision=row.get("revision", 0),
            generation=row.get("generation"),
        )

    def mode(self, session: str, surface: Surface) -> Mode:
        row = self.connection.execute(
            "SELECT mode FROM runtime.collaboration_sessions WHERE actor_id=%s AND session_key=%s",
            (self.actor_id, session),
        ).fetchone()
        return (row or {}).get("mode") or DEFAULT_MODE[surface]

    def save(self, session: str, surface: Surface, data: CollaborationUpdate):
        current = self.get(session, surface, lock=True)
        if (data.generation != current.generation or data.expected_revision != current.revision
                or data.defaults_revision != current.defaults_revision):
            raise BusinessError("stale_version", "协作状态已变化，请重新查看。")
        changes = data.model_fields_set.intersection({"mode", "approval", "access"})
        if not changes:
            raise BusinessError("invalid_request", "请选择要调整的协作设置。")
        if current.generation is None:
            row = self.connection.execute(
                "INSERT INTO runtime.collaboration_sessions "
                "(actor_id,session_key,generation,mode,approval,access) "
                "VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING generation",
                (self.actor_id, session, uuid4(), data.mode, data.approval, data.access),
            ).fetchone()
            if not row:
                raise BusinessError("stale_version", "协作设置已在另一处修改。")
        else:
            self.connection.execute(
                "UPDATE runtime.collaboration_sessions SET "
                "mode=CASE WHEN %s THEN %s ELSE mode END,"
                "approval=CASE WHEN %s THEN %s ELSE approval END,"
                "access=CASE WHEN %s THEN %s ELSE access END,revision=revision+1 "
                "WHERE actor_id=%s AND generation=%s",
                ("mode" in changes, data.mode, "approval" in changes, data.approval,
                 "access" in changes, data.access, self.actor_id, current.generation),
            )
        return self.get(session, surface)

    def context(self, session: str) -> WorkContext | None:
        row = self.connection.execute(
            "SELECT work_context FROM runtime.collaboration_sessions "
            "WHERE actor_id=%s AND session_key=%s", (self.actor_id, session),
        ).fetchone()
        if row and row["work_context"]:
            return WorkContext.model_validate(row["work_context"])
        return None

    def bind(self, session: str, context: WorkContext):
        self.get(session, "work", create=True, lock=True)
        existing = self.context(session)
        if existing and existing.work_id != context.work_id:
            raise BusinessError("stale_version", "请在对应作品的对话中继续。")
        self.connection.execute(
            "UPDATE runtime.collaboration_sessions SET work_context=%s "
            "WHERE actor_id=%s AND session_key=%s",
            (Jsonb(context.model_dump(mode="json", exclude_none=True)), self.actor_id, session),
        )

    def end(self, session: str, generation: UUID):
        self.connection.execute(
            "DELETE FROM runtime.collaboration_sessions WHERE actor_id=%s "
            "AND session_key=%s AND generation=%s", (self.actor_id, session, generation),
        )
        self.connection.execute(
            "UPDATE runtime.user_waits SET status='cancelled',request=request-'continuation' "
            "WHERE actor_id=%s AND generation=%s "
            "AND status IN ('waiting','suspended','answered')", (self.actor_id, generation),
        )

    def detach(self, work_id: UUID):
        rows = self.connection.execute(
            "SELECT session_key,generation FROM runtime.collaboration_sessions "
            "WHERE actor_id=%s AND work_context->>'work_id'=%s FOR UPDATE",
            (self.actor_id, str(work_id)),
        ).fetchall()
        for row in rows:
            self.end(row["session_key"], row["generation"])

    def sign_out(self):
        self.connection.execute(
            "DELETE FROM runtime.collaboration_sessions WHERE actor_id=%s", (self.actor_id,),
        )
        self.connection.execute(
            "UPDATE runtime.user_waits SET status='cancelled',request=request-'continuation' "
            "WHERE actor_id=%s AND status IN ('waiting','suspended','answered')",
            (self.actor_id,),
        )
