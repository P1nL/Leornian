"""A learner's works and their optional links to confirmed course tasks."""

from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.types.json import Jsonb

from leornian.modules.identity.contracts import Actor
from leornian.modules.learning.portfolio_contracts import (
    WorkCreate,
    WorkDiscussion,
    WorkDocument,
    WorkLink,
    WorkPublish,
    WorkSave,
    WorkSummary,
    WorkText,
    WorkThread,
    WorkVersion,
    WorkVersionSummary,
    snapshot_project,
)
from leornian.shared_kernel.errors import BusinessError


def _link(row):
    return WorkLink(**{key: row[key] for key in WorkLink.model_fields}) if row["plan_id"] else None


def _version(row):
    project = snapshot_project(row.get("local_files"))
    return WorkVersion(
        link=_link(row), runner_language=project.language if project else None,
        **{key: row[key] for key in WorkVersion.model_fields if key in row},
    )


class Works:
    def __init__(self, connection: Connection):
        self.db = connection

    def course(self, actor: Actor, plan_id: UUID, *, editing: bool = False):
        row = self.db.execute(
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

    def validate_link(self, actor: Actor, link: WorkLink):
        course = self.course(actor, link.plan_id, editing=True)
        if course["active_revision"] != link.plan_revision:
            raise BusinessError("stale_version", "课程已更新，请选择当前节点。")
        if not any(node["key"] == link.node_key for node in course["nodes"]):
            raise BusinessError("not_found", "Course node not found.")

    def require(self, actor: Actor, work_id: UUID, *, lock: bool = False):
        row = self.db.execute(
            "SELECT id,title,kind,opened_at FROM learning.works "
            "WHERE id=%s AND actor_id=%s AND detached_at IS NULL"
            + (" FOR UPDATE" if lock else ""),
            (work_id, actor.id),
        ).fetchone()
        if not row:
            raise BusinessError("not_found", "作品不存在或已解除关联。")
        return row

    def catalog(self, actor: Actor, work_id: UUID | None = None) -> list[WorkSummary]:
        statement = (
            "SELECT w.id,w.title,w.kind,w.opened_at,"
            "coalesce(jsonb_agg(jsonb_build_object('plan_id',l.plan_id,"
            "'plan_revision',l.plan_revision,'node_key',l.node_key) "
            "ORDER BY l.plan_id,l.node_key) FILTER (WHERE g.id IS NOT NULL),'[]') AS links "
            "FROM learning.works w LEFT JOIN learning.work_links l ON l.work_id=w.id "
            "LEFT JOIN learning.plans p ON p.id=l.plan_id AND p.actor_id=w.actor_id "
            "AND p.active_revision=l.plan_revision "
            "LEFT JOIN learning.goals g ON g.id=p.goal_id AND g.actor_id=w.actor_id "
            "AND g.deleted_at IS NULL WHERE w.actor_id=%s AND w.detached_at IS NULL "
        )
        args = [actor.id]
        if work_id:
            statement += "AND w.id=%s "
            args.append(work_id)
        rows = self.db.execute(
            statement + "GROUP BY w.id ORDER BY w.opened_at DESC,w.id", args,
        ).fetchall()
        return [WorkSummary(**row) for row in rows]

    def open(self, actor: Actor, work_id: UUID) -> WorkSummary:
        result = self.db.execute(
            "UPDATE learning.works SET opened_at=clock_timestamp() "
            "WHERE id=%s AND actor_id=%s AND detached_at IS NULL",
            (work_id, actor.id),
        )
        if not result.rowcount:
            raise BusinessError("not_found", "找不到这份作品。")
        return self.catalog(actor, work_id)[0]

    def create(self, actor: Actor, key: UUID, data: WorkCreate):
        request = data.model_dump(mode="json")
        if data.link:
            self.validate_link(actor, data.link)
        created = self.db.execute(
            "INSERT INTO learning.works(id,actor_id,kind,title,request_key,creation) "
            "VALUES (%s,%s,'internal',%s,%s,%s) ON CONFLICT(actor_id,request_key) DO NOTHING "
            "RETURNING id", (uuid4(), actor.id, data.title, key, Jsonb(request)),
        ).fetchone()
        if created:
            work_id = created["id"]
            if data.link:
                self._associate(work_id, data.link)
        else:
            row = self.db.execute(
                "SELECT id,creation FROM learning.works WHERE actor_id=%s AND request_key=%s",
                (actor.id, key),
            ).fetchone()
            if row["creation"] != request:
                raise BusinessError("idempotency_conflict", "创建请求已用于其他作品。")
            work_id = row["id"]
        return self.catalog(actor, work_id)[0]

    def register(self, actor: Actor, work_id: UUID, title: str, kind: str):
        self.db.execute(
            "INSERT INTO learning.works(id,actor_id,kind,title) VALUES(%s,%s,%s,%s) "
            "ON CONFLICT(id) DO NOTHING", (work_id, actor.id, kind, title),
        )
        row = self.require(actor, work_id, lock=True)
        if row["kind"] != kind:
            raise BusinessError("idempotency_conflict", "作品类型与原记录不一致。")

    def detach(self, actor: Actor, work_id: UUID):
        row = self.require(actor, work_id, lock=True)
        if row["kind"] != "local":
            raise BusinessError("precondition_failed", "请选择本地作品。")
        self.db.execute(
            "UPDATE learning.works SET detached_at=now() WHERE id=%s", (work_id,),
        )

    def _discussion_scope(self, work_id, link):
        if not link or not link.plan_id:
            return work_id
        row = self.db.execute(
            "SELECT l.discussion_id FROM learning.work_links l "
            "JOIN learning.plans p ON p.id=l.plan_id AND p.active_revision=l.plan_revision "
            "JOIN learning.goals g ON g.id=p.goal_id AND g.deleted_at IS NULL "
            "WHERE l.work_id=%s AND l.plan_id=%s AND l.plan_revision=%s AND l.node_key=%s",
            (work_id, link.plan_id, link.plan_revision, link.node_key),
        ).fetchone()
        if not row:
            raise BusinessError("stale_version", "课程节点关联已变化，请重新打开作品。")
        return row["discussion_id"]

    def thread(self, actor, work_id, anchor):
        work = self.require(actor, work_id, lock=True)
        scope = self._discussion_scope(work_id, anchor.link)
        key = (
            work_id, scope, anchor.path, anchor.start_offset, anchor.selection_length,
            anchor.revision if anchor.selection_length else "",
        )
        row = self.db.execute(
            "INSERT INTO learning.work_threads"
            "(work_id,scope_id,path,start_offset,selection_length,revision) "
            "VALUES(%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT(work_id,scope_id,path,start_offset,selection_length,revision) "
            "DO UPDATE SET opened_at=clock_timestamp() RETURNING session_id", key,
        ).fetchone()
        related = self.db.execute(
            "SELECT session_id,path,start_offset,selection_length,revision "
            "FROM learning.work_threads WHERE work_id=%s AND scope_id=%s AND session_id<>%s "
            "AND (path<>'' OR selection_length>0) ORDER BY opened_at DESC",
            (work_id, scope, row["session_id"]),
        )
        return WorkThread(session_id=row["session_id"].hex, related=[
            WorkDiscussion(**{**item, "session_id": item["session_id"].hex}, link=anchor.link)
            for item in related
        ]), work["title"]

    def require_thread(self, actor, work_id, session_id, context=None):
        self.require(actor, work_id)
        try:
            key = UUID(str(session_id))
        except ValueError:
            raise BusinessError("not_found", "找不到对应的作品讨论。") from None
        row = self.db.execute(
            "SELECT scope_id FROM learning.work_threads WHERE work_id=%s AND session_id=%s",
            (work_id, key),
        ).fetchone()
        if key.hex != str(session_id) or not row:
            raise BusinessError("not_found", "找不到对应的作品讨论。")
        if row["scope_id"] != self._discussion_scope(work_id, context):
            raise BusinessError("stale_version", "讨论范围已变化，请重新打开作品。")

    def linked_sessions(self, actor, work_id, link):
        self.require(actor, work_id, lock=True)
        return [row["session_id"].hex for row in self.db.execute(
            "SELECT t.session_id FROM learning.work_threads t "
            "JOIN learning.work_links l ON t.work_id=l.work_id AND t.scope_id=l.discussion_id "
            "WHERE l.work_id=%s AND l.plan_id=%s AND l.plan_revision=%s AND l.node_key=%s",
            (work_id, link.plan_id, link.plan_revision, link.node_key),
        )]

    def require_version_link(self, actor, work):
        self.require(actor, work.work_id)
        if not self.db.execute(
            "SELECT 1 FROM learning.work_links WHERE work_id=%s AND plan_id=%s "
            "AND plan_revision=%s AND node_key=%s",
            (work.work_id, work.plan_id, work.plan_revision, work.node_key),
        ).fetchone():
            raise BusinessError("stale_version", "本版作品与课程节点的关联已解除。")

    def _associate(self, work_id, link):
        self.db.execute(
            "INSERT INTO learning.work_links(work_id,plan_id,plan_revision,node_key) "
            "VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            (work_id, link.plan_id, link.plan_revision, link.node_key),
        )

    def link(self, actor: Actor, work_id: UUID, link: WorkLink, *, remove=False):
        self.validate_link(actor, link)
        self.require(actor, work_id, lock=True)
        if remove:
            self.db.execute(
                "DELETE FROM learning.work_links WHERE work_id=%s AND plan_id=%s "
                "AND plan_revision=%s AND node_key=%s",
                (work_id, link.plan_id, link.plan_revision, link.node_key),
            )
            self.db.execute(
                "UPDATE learning.portfolio_drafts SET plan_id=NULL,"
                "document=document-'plan_revision'-'node_key',revision=revision+1,"
                "id=gen_random_uuid() WHERE work_id=%s AND plan_id=%s "
                "AND document->>'plan_revision'=%s AND document->>'node_key'=%s",
                (work_id, link.plan_id, str(link.plan_revision), link.node_key),
            )
        else:
            self._associate(work_id, link)
        return self.catalog(actor, work_id)[0]

    def versions(self, actor: Actor, work_id: UUID):
        self.require(actor, work_id)
        rows = self.db.execute(
            "SELECT id,title,version,created_at,parent_version_id,reused_version_id,"
            "plan_id,plan_revision,node_key FROM learning.portfolio_versions "
            "WHERE work_id=%s ORDER BY version DESC", (work_id,),
        )
        return [WorkVersionSummary(
            link=_link(row),
            **{key: row[key] for key in WorkVersionSummary.model_fields if key != "link"},
        ) for row in rows]

    def version(self, actor: Actor, work_id: UUID, version_id: UUID) -> WorkVersion:
        self.require(actor, work_id)
        row = self.db.execute(
            "SELECT * FROM learning.portfolio_versions WHERE work_id=%s AND id=%s",
            (work_id, version_id),
        ).fetchone()
        if not row:
            raise BusinessError("not_found", "找不到这份作品版本。")
        return _version(row)

    def document(self, actor: Actor, work_id: UUID) -> WorkDocument:
        work = self.require(actor, work_id)

        def active_link(row):
            link = _link(row)
            return link if link and link in self.catalog(actor, work_id)[0].links else None

        draft = self.db.execute(
            "SELECT id,revision,document,plan_id FROM learning.portfolio_drafts WHERE work_id=%s",
            (work_id,),
        ).fetchone()
        if draft:
            text = draft["document"]
            return WorkDocument(
                work_id=work_id, id=draft["id"], revision=draft["revision"],
                link=active_link({**text, "plan_id": draft["plan_id"]}),
                **{key: text[key] for key in WorkText.model_fields if key in text},
            )
        version = self.db.execute(
            "SELECT * FROM learning.portfolio_versions WHERE work_id=%s "
            "ORDER BY version DESC LIMIT 1", (work_id,),
        ).fetchone()
        if version:
            return WorkDocument(
                work_id=work_id, revision=0, id=version["id"], link=active_link(version),
                parent_version_id=version["id"], title=version["title"],
                content=version["content"], project=version["project"], sources=version["sources"],
            )
        return WorkDocument(
            work_id=work_id, id=None, revision=0, link=None, parent_version_id=None,
            title=work["title"], content="",
        )

    def _begin(self, actor, work_id, data, *, legacy=False):
        if data.link:
            self.validate_link(actor, data.link)
        if legacy:
            self.register(actor, work_id, data.title, "internal")
        work = self.require(actor, work_id, lock=True)
        if data.link and legacy:
            self._associate(work_id, data.link)
        elif data.link and not self.db.execute(
            "SELECT 1 FROM learning.work_links WHERE work_id=%s AND plan_id=%s "
            "AND plan_revision=%s AND node_key=%s",
            (work_id, data.link.plan_id, data.link.plan_revision, data.link.node_key),
        ).fetchone():
            raise BusinessError("stale_version", "请先确认作品与课程节点的关联。")
        return work

    def validate_source(self, work_id, data):
        latest = self.db.execute(
            "SELECT id,version FROM learning.portfolio_versions WHERE work_id=%s "
            "ORDER BY version DESC LIMIT 1", (work_id,),
        ).fetchone()
        if data.parent_version_id != (latest["id"] if latest else None):
            raise BusinessError("stale_version", "请先读取最新版本。")
        if data.reused_version_id and not self.db.execute(
            "SELECT 1 FROM learning.portfolio_versions WHERE work_id=%s AND id=%s",
            (work_id, data.reused_version_id),
        ).fetchone():
            raise BusinessError("not_found", "找不到复用的原稿。")
        return latest["version"] + 1 if latest else 1

    def _touch(self, work_id, title):
        self.db.execute(
            "UPDATE learning.works SET title=%s,opened_at=clock_timestamp() WHERE id=%s",
            (title, work_id),
        )

    @staticmethod
    def _body(data):
        text = data.model_dump(mode="json", include=set(WorkText.model_fields))
        if data.link:
            text.update(plan_revision=data.link.plan_revision, node_key=data.link.node_key)
        return text

    def save(self, actor: Actor, work_id: UUID, data: WorkSave, *, legacy=False) -> WorkDocument:
        work = self._begin(actor, work_id, data, legacy=legacy)
        if work["kind"] != "internal":
            raise BusinessError("precondition_failed", "本地作品直接保存到原文件。")
        self.validate_source(work_id, data)
        plan_id = data.link.plan_id if data.link else None
        text = self._body(data)
        current = self.db.execute(
            "SELECT revision,document,plan_id FROM learning.portfolio_drafts WHERE work_id=%s",
            (work_id,),
        ).fetchone()
        if current and current["document"] == text and current["plan_id"] == plan_id:
            return self.document(actor, work_id)
        if data.expected_revision != (current["revision"] if current else 0):
            raise BusinessError("stale_version", "草稿已在其他页面修改，请先读取最新草稿。")
        self.db.execute(
            "INSERT INTO learning.portfolio_drafts(work_id,plan_id,revision,document) "
            "VALUES(%s,%s,%s,%s) ON CONFLICT(work_id) DO UPDATE SET "
            "plan_id=excluded.plan_id,revision=excluded.revision,document=excluded.document,"
            "id=excluded.id",
            (work_id, plan_id, data.expected_revision + 1, Jsonb(text)),
        )
        self._touch(work_id, data.title)
        return self.document(actor, work_id)

    def replay(self, actor, work_id, key, data):
        row = self.db.execute(
            "SELECT v.* FROM learning.portfolio_versions v "
            "JOIN learning.works w ON w.id=v.work_id "
            "WHERE w.actor_id=%s AND w.detached_at IS NULL AND v.work_id=%s AND v.request_key=%s",
            (actor.id, work_id, key),
        ).fetchone()
        if not row:
            return None
        if (data.link != _link(row)
                or any(row[field] != value for field, value in self._body(data).items())
                or data.local_revisions != row["local_revisions"]):
            raise BusinessError("idempotency_conflict", "请求已用于另一份作品内容。")
        return _version(row)

    def publish(
        self, actor: Actor, work_id: UUID, key: str, data: WorkPublish, *,
        legacy=False, local_files=None, git_commit=None, git_changes=None,
    ) -> WorkVersion:
        work = self._begin(actor, work_id, data, legacy=legacy)
        original = self.replay(actor, work_id, key, data)
        if original:
            return original
        if work["kind"] == "local":
            if (not local_files or data.project
                    or set(local_files) != set(data.local_revisions or {})):
                raise BusinessError("precondition_failed", "请核对要保留的本地文件。")
        elif local_files is not None or data.local_revisions is not None:
            raise BusinessError("precondition_failed", "内部作品不能提交本地文件引用。")
        if not data.content.strip():
            raise BusinessError("precondition_failed", "请先填写作品内容。")
        version = self.validate_source(work_id, data)
        if not legacy:
            draft = self.db.execute(
                "SELECT revision FROM learning.portfolio_drafts WHERE work_id=%s", (work_id,),
            ).fetchone()
            if data.expected_revision != (draft["revision"] if draft else 0):
                raise BusinessError("stale_version", "请先读取最新草稿。")
        link = data.link
        row = self.db.execute(
            "INSERT INTO learning.portfolio_versions "
            "(id,work_id,plan_id,plan_revision,node_key,version,parent_version_id,"
            "reused_version_id,"
            "request_key,title,content,decisions,verification,assistance,assistance_details,"
            "scope,sources,project,local_files,local_revisions,git_commit,git_changes) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
            "RETURNING *",
            (
                uuid4(), work_id, link.plan_id if link else None,
                link.plan_revision if link else None,
                link.node_key if link else None, version, data.parent_version_id,
                data.reused_version_id, key, data.title, data.content, data.decisions,
                data.verification, data.assistance, data.assistance_details,
                data.scope, data.sources,
                Jsonb(data.project.model_dump()) if data.project else None,
                Jsonb(local_files) if local_files else None,
                Jsonb(data.local_revisions) if data.local_revisions else None,
                git_commit, git_changes,
            ),
        ).fetchone()
        if legacy:
            self.db.execute(
                "DELETE FROM learning.portfolio_drafts WHERE work_id=%s AND plan_id=%s "
                "AND document=%s", (work_id, link.plan_id, Jsonb(self._body(data))),
            )
        else:
            self.db.execute("DELETE FROM learning.portfolio_drafts WHERE work_id=%s", (work_id,))
        self._touch(work_id, data.title)
        return _version(row)
