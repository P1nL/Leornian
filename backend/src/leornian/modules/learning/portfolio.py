from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.types.json import Jsonb

from leornian.modules.identity.contracts import Actor
from leornian.modules.learning.portfolio_contracts import (
    PortfolioDraft,
    PortfolioDraftInput,
    PortfolioHistory,
    PortfolioSubmission,
    PortfolioVersion,
)
from leornian.shared_kernel.errors import BusinessError


def _version(row) -> PortfolioVersion:
    return PortfolioVersion(**{field: row[field] for field in PortfolioVersion.model_fields})


class PortfolioService:
    def __init__(self, connection: Connection):
        self.connection = connection

    def _course(self, actor: Actor, plan_id: UUID, *, editing: bool = False):
        row = self.connection.execute(
            "SELECT p.active_revision, r.document->'nodes' AS nodes "
            "FROM learning.plans p JOIN learning.goals g "
            "ON g.id=p.goal_id AND g.actor_id=p.actor_id "
            "JOIN learning.plan_confirmations c ON c.plan_id=p.id AND c.revision=p.active_revision "
            "JOIN learning.plan_revisions r ON r.plan_id=p.id AND r.revision=p.active_revision "
            "WHERE p.id=%s AND p.actor_id=%s AND g.deleted_at IS NULL "
            + ("FOR UPDATE OF p FOR SHARE OF g" if editing else ""),
            (plan_id, actor.id),
        ).fetchone()
        if not row:
            raise BusinessError("not_found", "Confirmed course not found.")
        return row

    def history(self, actor: Actor, plan_id: UUID) -> PortfolioHistory:
        course = self._course(actor, plan_id)
        rows = self.connection.execute(
            "SELECT id,plan_id,plan_revision,node_key,version,parent_version_id,reused_version_id,"
            "title,created_at FROM learning.portfolio_versions "
            "WHERE plan_id=%s ORDER BY version DESC",
            (plan_id,),
        ).fetchall()
        return PortfolioHistory(
            plan_id=plan_id, plan_revision=course["active_revision"], versions=rows,
            has_draft=bool(self.connection.execute(
                "SELECT 1 FROM learning.portfolio_drafts WHERE plan_id=%s", (plan_id,),
            ).fetchone()),
        )

    def contributions(self, actor, plan_id, revision, *, latest_only=False):
        """Public evidence metadata for a revision, excluding work text and learner notes."""
        return self.connection.execute(
            "SELECT v.id,v.version,v.node_key,v.created_at,v.scope,v.assistance,"
            "v.decisions<>'' AS has_decisions,v.verification<>'' AS has_verification,"
            "v.project->>'language' AS project_language,"
            "coalesce(jsonb_array_length(v.project->'files'),0) AS file_count "
            "FROM learning.portfolio_versions v JOIN learning.plans p ON p.id=v.plan_id "
            "JOIN learning.goals g ON g.id=p.goal_id AND g.deleted_at IS NULL "
            "WHERE p.actor_id=%s AND p.id=%s AND v.plan_revision=%s ORDER BY v.version DESC "
            + ("LIMIT 1" if latest_only else ""),
            (actor.id, plan_id, revision),
        ).fetchall()

    def get_version(
        self, actor: Actor, version_id: UUID, *, active: bool = False,
    ) -> PortfolioVersion:
        row = self.connection.execute(
            "SELECT v.*,p.active_revision FROM learning.portfolio_versions v "
            "JOIN learning.plans p ON p.id=v.plan_id "
            "JOIN learning.goals g ON g.id=p.goal_id AND g.actor_id=p.actor_id "
            "WHERE v.id=%s AND p.actor_id=%s AND g.deleted_at IS NULL",
            (version_id, actor.id),
        ).fetchone()
        if not row:
            raise BusinessError("not_found", "Portfolio version not found.")
        if active and row["active_revision"] != row["plan_revision"]:
            raise BusinessError("stale_version", "请在当前路线下保存作品后再运行。")
        return _version(row)

    def draft(self, actor: Actor, plan_id: UUID) -> PortfolioDraft | None:
        self._course(actor, plan_id)
        row = self.connection.execute(
            "SELECT id,revision,document FROM learning.portfolio_drafts WHERE plan_id=%s",
            (plan_id,),
        ).fetchone()
        return PortfolioDraft(
            id=row["id"], plan_id=plan_id, revision=row["revision"], **row["document"],
        ) if row else None

    def current_draft(self, actor, plan_id, draft_id):
        draft = self.draft(actor, plan_id)
        if not draft or draft.id != draft_id:
            raise BusinessError("stale_version", "草稿已更新，请重新读取。")
        self._validate_source(plan_id, self._course(actor, plan_id), draft)
        return draft

    def selected_file(self, actor, plan_id, data):
        draft = self.current_draft(actor, plan_id, data.draft_id)
        files = draft.project.files if draft.project else []
        item = next((source for source in files if source.path == data.path), None)
        if draft.revision != data.base_revision or not item or not item.content.startswith(
            data.before_text, data.start_offset,
        ):
            raise BusinessError("stale_version", "选中的代码已变更，请重新选择。")
        return draft, item

    def apply_edit(self, actor, plan_id, data, replacement):
        draft, item = self.selected_file(actor, plan_id, data)
        offset = data.start_offset
        document = draft.model_dump(exclude={"id", "plan_id", "revision"})
        for file in document["project"]["files"]:
            if file["path"] == item.path:
                file["content"] = (
                    item.content[:offset] + replacement
                    + item.content[offset + len(data.before_text):]
                )
        document["assistance"] = "ai_assisted"
        try:
            update = PortfolioDraftInput(**document, expected_revision=draft.revision)
        except ValueError:
            raise BusinessError("precondition_failed", "替换后工程超过文件大小限制。") from None
        return self.save_draft(actor, plan_id, update)

    def save_draft(self, actor: Actor, plan_id: UUID, data: PortfolioDraftInput) -> PortfolioDraft:
        course = self._course(actor, plan_id, editing=True)
        self._validate_source(plan_id, course, data)
        document = data.model_dump(mode="json", exclude={"expected_revision"})
        current = self.draft(actor, plan_id)
        if current and current.model_dump(
            mode="json", exclude={"id", "plan_id", "revision"},
        ) == document:
            return current
        if data.expected_revision != (current.revision if current else 0):
            raise BusinessError("stale_version", "草稿已在其他页面修改，请先读取最新草稿。")
        revision = data.expected_revision + 1
        row = self.connection.execute(
            "INSERT INTO learning.portfolio_drafts(plan_id,revision,document) VALUES(%s,%s,%s) "
            "ON CONFLICT(plan_id) DO UPDATE SET revision=excluded.revision,"
            "document=excluded.document,id=excluded.id RETURNING id",
            (plan_id, revision, Jsonb(document)),
        ).fetchone()
        return PortfolioDraft(id=row["id"], plan_id=plan_id, revision=revision, **document)

    def _validate_source(self, plan_id, course, data):
        if data.plan_revision != course["active_revision"]:
            raise BusinessError("stale_version", "The active course revision has changed.")
        if not any(node["key"] == data.node_key for node in course["nodes"]):
            raise BusinessError("not_found", "Course node not found.")
        latest = self.connection.execute(
            "SELECT id,version FROM learning.portfolio_versions WHERE plan_id=%s "
            "ORDER BY version DESC LIMIT 1", (plan_id,),
        ).fetchone()
        if data.parent_version_id != (latest["id"] if latest else None):
            raise BusinessError("stale_version", "Review the latest version before saving.")
        if data.reused_version_id and not self.connection.execute(
            "SELECT 1 FROM learning.portfolio_versions WHERE plan_id=%s AND id=%s",
            (plan_id, data.reused_version_id),
        ).fetchone():
            raise BusinessError("not_found", "Source version not found in this course.")
        return latest

    def submit(
        self, actor: Actor, plan_id: UUID, key: str, data: PortfolioSubmission,
    ) -> PortfolioVersion:
        # Lock the same plan row as route confirmation, including for a first submission.
        course = self._course(actor, plan_id, editing=True)
        existing = self.connection.execute(
            "SELECT * FROM learning.portfolio_versions WHERE plan_id=%s AND request_key=%s",
            (plan_id, key),
        ).fetchone()
        if existing:
            if any(existing[field] != value for field, value in data.model_dump().items()):
                raise BusinessError("idempotency_conflict", "Request used for another draft.")
            return _version(existing)
        latest = self._validate_source(plan_id, course, data)
        row = self.connection.execute(
            "INSERT INTO learning.portfolio_versions "
            "(id,plan_id,plan_revision,node_key,version,parent_version_id,reused_version_id,"
            "request_key,title,content,decisions,verification,assistance,assistance_details,"
            "scope,sources,project) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
            (
                uuid4(), plan_id, data.plan_revision, data.node_key,
                latest["version"] + 1 if latest else 1, data.parent_version_id,
                data.reused_version_id, key, data.title, data.content, data.decisions,
                data.verification, data.assistance, data.assistance_details,
                data.scope, data.sources,
                Jsonb(data.project.model_dump()) if data.project else None,
            ),
        ).fetchone()
        self.connection.execute(
            "DELETE FROM learning.portfolio_drafts WHERE plan_id=%s AND document=%s",
            (plan_id, Jsonb(data.model_dump(mode="json"))),
        )
        return _version(row)
