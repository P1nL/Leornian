from difflib import unified_diff

from leornian.modules.identity.application import Identity
from leornian.modules.identity.infrastructure import PgIdentityStore
from leornian.modules.learning.portfolio import PortfolioService
from leornian.shared_kernel.errors import BusinessError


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
            if before.plan_id != after.plan_id:
                raise BusinessError("not_found", "请对比同一课程的作品。")

        def files(version):
            items = version.project.files if version.project else []
            return {"work": version.content, **{"src/" + f.path: f.content for f in items}}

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
