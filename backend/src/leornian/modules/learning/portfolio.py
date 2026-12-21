from uuid import UUID

from psycopg import Connection

from leornian.modules.identity.contracts import Actor
from leornian.modules.learning.portfolio_contracts import (
    PortfolioDraft,
    PortfolioDraftInput,
    PortfolioHistory,
    PortfolioSubmission,
    PortfolioVersion,
    WorkLink,
    WorkPublish,
    WorkSave,
    WorkText,
)
from leornian.modules.learning.portfolio_works import Works
from leornian.shared_kernel.errors import BusinessError


def _version(row) -> PortfolioVersion:
    return PortfolioVersion(**{field: row[field] for field in PortfolioVersion.model_fields})


class PortfolioService:
    def __init__(self, connection: Connection):
        self.connection = connection
        self.works = Works(connection)

    def history(self, actor: Actor, plan_id: UUID, work_id: UUID | None = None) -> PortfolioHistory:
        course = self.works.course(actor, plan_id)
        work_id = work_id or plan_id
        rows = self.connection.execute(
            "SELECT id,work_id,plan_id,plan_revision,node_key,version,parent_version_id,"
            "reused_version_id,"
            "title,created_at FROM learning.portfolio_versions "
            "WHERE plan_id=%s AND work_id=%s ORDER BY version DESC",
            (plan_id, work_id),
        ).fetchall()
        return PortfolioHistory(
            plan_id=plan_id, plan_revision=course["active_revision"], versions=rows,
            has_draft=bool(self.connection.execute(
                "SELECT 1 FROM learning.portfolio_drafts WHERE plan_id=%s AND work_id=%s",
                (plan_id, work_id),
            ).fetchone()),
        )

    def contributions(self, actor, plan_id, revision, *, latest_only=False):
        """Public evidence metadata for a revision, excluding work text and learner notes."""
        return self.connection.execute(
            "SELECT v.id,v.work_id,v.version,v.node_key,v.created_at,v.scope,v.assistance,"
            "(w.detached_at IS NULL AND l.work_id IS NOT NULL "
            "AND p.active_revision=v.plan_revision) AS active,"
            "v.decisions<>'' AS has_decisions,v.verification<>'' AS has_verification,"
            "v.project->>'language' AS project_language,"
            "v.local_files IS NOT NULL AS local_snapshot,"
            "coalesce(jsonb_array_length(v.project->'files'),"
            "(SELECT count(*) FROM jsonb_object_keys(v.local_files))) AS file_count "
            "FROM learning.portfolio_versions v JOIN learning.plans p ON p.id=v.plan_id "
            "JOIN learning.goals g ON g.id=p.goal_id AND g.deleted_at IS NULL "
            "JOIN learning.works w ON w.id=v.work_id AND w.actor_id=p.actor_id "
            "LEFT JOIN learning.work_links l ON l.work_id=v.work_id AND l.plan_id=v.plan_id "
            "AND l.plan_revision=v.plan_revision AND l.node_key=v.node_key "
            "WHERE p.actor_id=%s AND p.id=%s AND v.plan_revision=%s "
            + ("AND w.detached_at IS NULL AND l.work_id IS NOT NULL " if latest_only else "")
            + "ORDER BY v.created_at DESC,v.version DESC "
            + ("LIMIT 1" if latest_only else ""),
            (actor.id, plan_id, revision),
        ).fetchall()

    def edit_decisions(self, actor, plan_id, revision):
        return self.connection.execute(
            "SELECT s.id,s.portfolio_work_id AS work_id,"
            "(s.request->>'draft_id')::uuid AS draft_id,s.portfolio_node_key AS node_key,"
            "s.accepted,s.decided_at FROM learning.note_suggestion_requests s "
            "JOIN learning.plans p ON p.id=s.portfolio_plan_id AND p.actor_id=s.actor_id "
            "JOIN learning.goals g ON g.id=p.goal_id AND g.deleted_at IS NULL "
            "WHERE s.actor_id=%s AND s.portfolio_plan_id=%s AND s.portfolio_plan_revision=%s "
            "AND s.accepted IS NOT NULL ORDER BY s.decided_at,s.id",
            (actor.id, plan_id, revision),
        ).fetchall()

    def active_local_links(self, actor, plan_id, revision):
        return {
            (row["work_id"], row["node_key"]) for row in self.connection.execute(
                "SELECT l.work_id,l.node_key FROM learning.work_links l "
                "JOIN learning.works w ON w.id=l.work_id AND w.detached_at IS NULL "
                "JOIN learning.plans p ON p.id=l.plan_id AND p.actor_id=w.actor_id "
                "JOIN learning.goals g ON g.id=p.goal_id AND g.deleted_at IS NULL "
                "WHERE w.actor_id=%s AND w.kind='local' AND l.plan_id=%s "
                "AND l.plan_revision=%s AND p.active_revision=l.plan_revision",
                (actor.id, plan_id, revision),
            )
        }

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

    def prior_version(self, actor: Actor, work: PortfolioVersion) -> PortfolioVersion | None:
        if not work.parent_version_id:
            return None
        row = self.connection.execute(
            "SELECT v.* FROM learning.portfolio_versions v JOIN learning.plans p "
            "ON p.id=v.plan_id WHERE v.work_id=%s AND v.id=%s AND p.actor_id=%s AND p.id=%s",
            (work.work_id, work.parent_version_id, actor.id, work.plan_id),
        ).fetchone()
        return _version(row) if row else None

    def draft(
        self, actor: Actor, plan_id: UUID, work_id: UUID | None = None,
    ) -> PortfolioDraft | None:
        self.works.course(actor, plan_id)
        row = self.connection.execute(
            "SELECT id,work_id,revision,document FROM learning.portfolio_drafts "
            "WHERE plan_id=%s AND work_id=%s", (plan_id, work_id or plan_id),
        ).fetchone()
        return PortfolioDraft(
            id=row["id"], work_id=row["work_id"], plan_id=plan_id,
            revision=row["revision"], **row["document"],
        ) if row else None

    def current_draft(self, actor, plan_id, draft_id):
        row = self.connection.execute(
            "SELECT work_id FROM learning.portfolio_drafts WHERE plan_id=%s AND id=%s",
            (plan_id, draft_id),
        ).fetchone()
        draft = self.draft(actor, plan_id, row["work_id"]) if row else None
        if not draft or draft.id != draft_id:
            raise BusinessError("stale_version", "草稿已更新，请重新读取。")
        course = self.works.course(actor, plan_id)
        if draft.plan_revision != course["active_revision"]:
            raise BusinessError("stale_version", "课程已更新，请重新读取草稿。")
        self.works.validate_source(draft.work_id, draft)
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
        document = draft.model_dump(exclude={"id", "work_id", "plan_id", "revision"})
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
        return self.save_draft(actor, plan_id, update, draft.work_id)

    def save_draft(
        self, actor: Actor, plan_id: UUID, data: PortfolioDraftInput, work_id: UUID | None = None,
    ) -> PortfolioDraft:
        work_id = work_id or plan_id
        result = self.works.save(actor, work_id, WorkSave(
            link=WorkLink(
                plan_id=plan_id, plan_revision=data.plan_revision, node_key=data.node_key,
            ),
            expected_revision=data.expected_revision,
            **data.model_dump(include=set(WorkText.model_fields)),
        ), legacy=work_id == plan_id)
        return PortfolioDraft(
            id=result.id, revision=result.revision, work_id=work_id, plan_id=plan_id,
            **data.model_dump(exclude={"expected_revision"}),
        )

    def submit(
        self, actor: Actor, plan_id: UUID, key: str, data: PortfolioSubmission,
    ) -> PortfolioVersion:
        self.works.course(actor, plan_id, editing=True)
        request = WorkPublish(
            link=WorkLink(
                plan_id=plan_id, plan_revision=data.plan_revision, node_key=data.node_key,
            ),
            expected_revision=0, **data.model_dump(include=set(WorkText.model_fields)),
        )
        version = self.works.replay(actor, plan_id, key, request)
        if not version:
            version = self.works.publish(actor, plan_id, key, request, legacy=True)
        return self.get_version(actor, version.id)
