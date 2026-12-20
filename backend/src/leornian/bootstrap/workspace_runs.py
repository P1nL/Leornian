import json
from dataclasses import dataclass
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

from leornian.modules.execution.application import Execution
from leornian.modules.execution.contracts import ProjectProgram
from leornian.modules.execution.environments import Environments
from leornian.modules.identity.application import Identity
from leornian.modules.identity.infrastructure import PgIdentityStore
from leornian.shared_kernel.errors import BusinessError


@dataclass(frozen=True)
class WorkspaceGrant:
    actor: UUID
    session_digest: str
    grant_id: UUID

    @classmethod
    def read(cls, owner_file):
        if owner_file:
            owner = Path(owner_file)
            try:
                data = json.loads(owner.with_name("chat-runner.json").read_text(encoding="utf8"))
                if data["actor"] == json.loads(owner.read_text(encoding="utf8"))["actor"]:
                    return cls(UUID(data["actor"]), data["session_digest"], UUID(data["grant_id"]))
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                pass
        raise BusinessError("precondition_failed", "请先在本机设置中允许对话运行 Python。")


class WorkspaceRuns:
    def __init__(self, database, owner_file):
        self.database = database
        self.owner_file = owner_file

    def submit(self, grant, session, turn, code, stdin):
        command_id = uuid5(NAMESPACE_URL, json.dumps(
            ["leornian.workspace.python", str(grant.actor), session, turn, code, stdin],
            ensure_ascii=True,
        ))
        with self.database.transaction() as connection:
            actor = self._actor(connection, grant)
            execution = Execution(connection)
            row = execution.example(actor, command_id)
            if row:
                self._same_grant(row, grant)
                return command_id
            environments = Environments(connection)
            snapshot = environments.snapshot(actor)
            if snapshot.engine.status != "ready":
                raise BusinessError("precondition_failed", "本机 Runner 未就绪，程序尚未运行。")
            demand = next((item for item in snapshot.demands if item.plan_id is None
                           and item.requirement.recipe_id == "python-standard.v1"
                           and item.decision == "allow" and item.status == "ready"), None)
            if not demand or not demand.release:
                raise BusinessError(
                    "precondition_failed", "请在首次设置中准备本机 Python 标准库环境。",
                )
            release = environments.require_release(
                actor, demand.release.id, profile="project-stdio.v1", language="python",
            )
            execution.enqueue_example(actor, grant.session_digest, {
                "kind": "workspace_python", "command_id": str(command_id),
                "grant_id": str(grant.grant_id), "code": code, "stdin": stdin,
            }, release.environment())
        return command_id

    def _actor(self, connection, grant):
        actor = Identity(PgIdentityStore(connection, serialize_actor=True)).authenticate_digest(
            grant.session_digest,
        )
        if actor.id != grant.actor or WorkspaceGrant.read(self.owner_file) != grant:
            raise BusinessError("unauthorized", "本机对话的执行许可已更改。")
        return actor

    @staticmethod
    def _same_grant(row, grant):
        data = row["example_input"]
        if (data.get("kind") != "workspace_python" or data.get("grant_id") != str(grant.grant_id)
                or row["session_digest"] != grant.session_digest):
            raise BusinessError("unauthorized", "这次运行不属于当前执行许可。")

    def receipt(self, grant, command_id, *, cancel=False):
        with self.database.transaction() as connection:
            actor = self._actor(connection, grant)
            execution = Execution(connection)
            row = execution.example(actor, command_id, lock=cancel)
            if row is None:
                raise BusinessError("not_found", "未找到原运行回执。")
            self._same_grant(row, grant)
            if cancel and row["status"] in {"queued", "running"}:
                execution.abandon(row["id"], "learner_cancelled")
            return row["status"], row["report"] or {}

    @staticmethod
    def authorize(connection, actor, work, owner_file):
        grant = WorkspaceGrant.read(owner_file)
        if actor.id != grant.actor:
            raise BusinessError("unauthorized", "本机工作区身份已更改。")
        WorkspaceRuns._same_grant(work, grant)
        environment = work["program_environment"]
        release = Environments(connection).require_release(
            actor, UUID(environment["environment_release_id"]), profile="project-stdio.v1",
            language="python", runtime_version=environment["runtime_version"],
        )
        if release.recipe_id != "python-standard.v1":
            raise BusinessError("precondition_failed", "对话只能使用本机 Python 标准库环境。")
        data = work["example_input"]
        program = ProjectProgram(
            **release.environment(), files=[{"path": "main.py", "content": data["code"]}],
            entrypoint="main.py", inputs=[data["stdin"]],
        )
        return {"program": program}, False
