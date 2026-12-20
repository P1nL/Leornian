from difflib import unified_diff

from leornian.modules.identity.application import Identity
from leornian.modules.identity.infrastructure import PgIdentityStore
from leornian.modules.learning.portfolio import PortfolioService
from leornian.modules.learning.portfolio_contracts import WorkDocument, WorkSummary
from leornian.modules.learning.portfolio_works import Works
from leornian.shared_kernel.errors import BusinessError


def open_local_work(connection, actor, work_id, title) -> WorkSummary:
    works = Works(connection)
    works.register(actor, work_id, title, "local")
    return works.open(actor, work_id)


def unlink_local_work(connection, actor, work_id):
    Works(connection).detach(actor, work_id)


def read_work_document(connection, actor, work_id) -> WorkDocument:
    return Works(connection).document(actor, work_id)


class PortfolioWorkflow:
    def __init__(self, database):
        self.database = database

    def history(self, token, plan_id):
        with self.database.transaction(snapshot=True) as connection:
            actor = Identity(PgIdentityStore(connection)).authenticate(token)
            return PortfolioService(connection).history(actor, plan_id)

    def get_version(self, token, version_id):
        with self.database.transaction(snapshot=True) as connection:
            actor = Identity(PgIdentityStore(connection)).authenticate(token)
            return PortfolioService(connection).get_version(actor, version_id)

    def changes(self, token, version_id, base_id):
        with self.database.transaction(snapshot=True) as connection:
            actor = Identity(PgIdentityStore(connection)).authenticate(token)
            portfolio = PortfolioService(connection)
            before = portfolio.get_version(actor, base_id)
            after = portfolio.get_version(actor, version_id)
            if before.work_id != after.work_id:
                raise BusinessError("not_found", "请对比同一作品的版本。")

        def files(version):
            items = version.project.files if version.project else []
            return {
                "work": version.content,
                **{"src/" + f.path: f.content for f in items},
                **{"local/" + name: text for name, text in (version.local_files or {}).items()},
            }

        old, new = files(before), files(after)
        changes = []
        for path in sorted(old.keys() | new.keys()):
            if old.get(path) == new.get(path):
                continue
            changes.extend(unified_diff(
                old.get(path, "").splitlines(keepends=True),
                new.get(path, "").splitlines(keepends=True),
                fromfile=f"v{before.version}/{path}" if path in old else "/dev/null",
                tofile=f"v{after.version}/{path}" if path in new else "/dev/null",
            ))
        return "".join(line if line.endswith("\n") else line + "\n" for line in changes)

    def draft(self, token, plan_id):
        with self.database.transaction(snapshot=True) as connection:
            actor = Identity(PgIdentityStore(connection)).authenticate(token)
            return PortfolioService(connection).draft(actor, plan_id)

    def save_draft(self, token, plan_id, data):
        with self.database.transaction() as connection:
            actor = Identity(PgIdentityStore(connection)).authenticate(token)
            return PortfolioService(connection).save_draft(actor, plan_id, data)

    def submit(self, token, plan_id, key, data):
        with self.database.transaction() as connection:
            actor = Identity(PgIdentityStore(connection)).authenticate(token)
            return PortfolioService(connection).submit(actor, plan_id, key, data)
