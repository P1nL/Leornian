from contextlib import contextmanager

from leornian.agent_runtime.collaboration import Collaboration
from leornian.modules.identity.application import Identity
from leornian.modules.identity.infrastructure import PgIdentityStore
from leornian.modules.learning.portfolio_works import Works
from leornian.platform.workspace_search import WorkspaceSearch
from leornian.shared_kernel.errors import BusinessError


class WorkLibrary:
    def __init__(self, database, settings):
        self.database = database
        self.settings = settings

    @contextmanager
    def access(self, token, *, write=False):
        with self.database.transaction(snapshot=not write) as connection:
            actor = Identity(PgIdentityStore(connection)).authenticate(token)
            yield Works(connection), actor

    def catalog(self, token):
        with self.access(token) as (works, actor):
            return works.catalog(actor)

    def create(self, token, key, data):
        with self.access(token, write=True) as (works, actor):
            return works.create(actor, key, data)

    def open(self, token, work_id):
        with self.access(token, write=True) as (works, actor):
            return works.open(actor, work_id)

    def thread(self, token, work_id, anchor):
        with self.access(token, write=True) as (works, actor):
            if not WorkspaceSearch.for_actor(self.settings, actor):
                raise BusinessError("not_found", "请先连接当前工作区。")
            return works.thread(actor, work_id, anchor)

    def link(self, token, work_id, data, *, remove=False):
        with self.database.transaction() as connection:
            actor = Identity(PgIdentityStore(connection)).authenticate(token)
            works = Works(connection)
            sessions = works.linked_sessions(actor, work_id, data) if remove else []
            result = works.link(actor, work_id, data, remove=remove)
            controls = Collaboration(connection, actor.id)
            for session in sessions:
                generation = controls.get(session, "course_work").generation
                if generation:
                    controls.end(session, generation)
            return result

    def read(self, token, work_id):
        with self.access(token) as (works, actor):
            return works.document(actor, work_id)

    def save(self, token, work_id, data):
        with self.access(token, write=True) as (works, actor):
            return works.save(actor, work_id, data)

    def versions(self, token, work_id):
        with self.access(token) as (works, actor):
            return works.versions(actor, work_id)

    def version(self, token, work_id, version_id):
        with self.access(token) as (works, actor):
            return works.version(actor, work_id, version_id)

    def publish(self, token, work_id, key, data):
        with self.database.transaction() as connection:
            actor = Identity(PgIdentityStore(connection)).authenticate(token)
            works = Works(connection)
            original = works.replay(actor, work_id, key, data)
            if original:
                return original
            local_files = git_commit = git_changes = None
            if data.local_revisions:
                from leornian.bootstrap.host import read_local_snapshot

                if works.require(actor, work_id)["kind"] != "local":
                    raise BusinessError("precondition_failed", "请先打开本地作品。")
                local_files, git_commit, git_changes = read_local_snapshot(
                    connection, actor, work_id, data.local_revisions, self.settings,
                )
            return works.publish(
                actor, work_id, key, data, local_files=local_files,
                git_commit=git_commit, git_changes=git_changes,
            )
