"""Coordinate the learner's work catalogue with device-local files."""

import os
from contextlib import contextmanager
from pathlib import Path

from leornian.agent_runtime.collaboration import Collaboration
from leornian.agent_runtime.user_waits import UserWait
from leornian.bootstrap.portfolio import open_local_work, unlink_local_work
from leornian.modules.execution.local_files import LocalFiles, canonical_location, picked_location
from leornian.modules.execution.work_git import git_head, snapshot_changes
from leornian.modules.execution.work_operations import WorkOperations
from leornian.modules.identity.application import Identity
from leornian.modules.identity.infrastructure import PgIdentityStore
from leornian.modules.learning.portfolio_works import Works
from leornian.platform.models import UserModels
from leornian.platform.workspace_search import WorkspaceSearch
from leornian.shared_kernel.errors import BusinessError


def require_device(settings, actor):
    if not WorkspaceSearch.for_actor(settings, actor):
        raise BusinessError("unauthorized", "请使用当前设备上的作品所有者身份。")
    if os.name != "nt" and Path("/.dockerenv").exists():
        raise BusinessError("precondition_failed", "请在运行本机服务的桌面端打开本地作品。")


def work_course_links(summary, context):
    matches = [
        link for link in summary.links
        if link.plan_id == context.plan_id and (
            not context.node_key or (
                link.plan_revision == context.plan_revision and link.node_key == context.node_key
            )
        )
    ]
    if not matches:
        raise BusinessError("stale_version", "当前课程或节点关联已变化，请重新选择作品。")
    return [link.model_dump(mode="json") for link in matches]


def read_local_snapshot(connection, actor, work_id, revisions, settings):
    require_device(settings, actor)
    files = LocalFiles(connection, actor.id, work_id, writing=True, for_model=True)
    base = git_head(files)
    selected = {}
    for name, revision in revisions.items():
        item = files.read(name)
        if item.revision != revision:
            raise BusinessError("stale_version", "本地文件已有改动，请核对后再保存版本。")
        selected[name] = item.content
    changed = snapshot_changes(files, base, list(selected)) if base else None
    return selected, base, changed


def require_local_model_use(connection, actor, work_id, model, settings):
    require_device(settings, actor)
    LocalFiles(connection, actor.id, work_id, writing=True, for_model=True)
    if not model:
        raise BusinessError("model_unavailable", "请先选择可处理本地作品内容的模型。")
    UserModels(connection, settings).validate_binding(actor, model, require_private=True)


class HostWorkflow:
    def __init__(self, database, settings):
        self.database = database
        self.settings = settings

    @contextmanager
    def access(self, token):
        try:
            with self.database.transaction() as connection:
                actor = Identity(PgIdentityStore(connection)).authenticate(token)
                require_device(self.settings, actor)
                yield connection, actor
        except (OSError, ValueError, RuntimeError) as exc:
            if isinstance(exc, FileNotFoundError):
                raise BusinessError("not_found", "找不到本机文件或目录。") from None
            raise BusinessError("precondition_failed", "无法访问该位置，请检查本地文件。") from None

    def open(self, token, data):
        with self.access(token) as (connection, actor):
            return self.open_in(connection, actor, data.path, create=data.create)

    def select(self, token, operation_id, data):
        with self.access(token) as (connection, actor):
            operations = WorkOperations(connection, actor.id)
            row = operations.get(operation_id, lock=True)
            if (data.create or row["work_id"] or row["operation"] != "open"
                    or row["request"].get("path") or row["status"] != "pending"):
                raise BusinessError("precondition_failed", "当前操作无需选择本地作品。")
            wait = UserWait(
                self.database, actor.id, row["session_key"], row["turn_key"], row["call_key"],
            ).current(connection)
            if (wait["generation"] != row["generation"] or wait["kind"] != "approval"
                    or wait["status"] not in {"waiting", "suspended"}
                    or wait["request"].get("operation") != str(operation_id)):
                raise BusinessError("stale_version", "这次选择已经失效。")
            operations.pick(operation_id, picked_location(data.path))

    def open_in(self, connection, actor, raw, *, create):
        require_device(self.settings, actor)
        location = canonical_location(raw, create=create)
        work_id = LocalFiles.register(connection, actor.id, location, create=create)
        return open_local_work(connection, actor, work_id, location.name)

    def detach(self, token, work_id):
        with self.access(token) as (connection, actor):
            unlink_local_work(connection, actor, work_id)
            LocalFiles.detach(connection, actor.id, work_id)
            Collaboration(connection, actor.id).detach(work_id)

    def bind(self, token, session, context):
        with self.database.transaction() as connection:
            actor = Identity(PgIdentityStore(connection)).authenticate(token)
            works = Works(connection)
            metadata = works.require(actor, context.work_id)
            works.require_thread(actor, context.work_id, session, context)
            if context.plan_id:
                work_course_links(works.catalog(actor, context.work_id)[0], context)
            if metadata["kind"] == "local":
                require_device(self.settings, actor)
                files = LocalFiles(connection, actor.id, context.work_id)
                if context.path and files.read(context.path).revision != context.revision:
                    raise BusinessError("stale_version", "提问引用的文件已有新版本。")
            elif context.revision:
                document = works.document(actor, context.work_id)
                if str(document.id) != context.revision:
                    raise BusinessError("stale_version", "提问引用的草稿已有新版本。")
            Collaboration(connection, actor.id).bind(session, context)
