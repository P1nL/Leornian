import io
import json
from uuid import UUID
from zipfile import ZIP_DEFLATED, ZipFile

from leornian.modules.assessment.gates import Gates
from leornian.modules.execution.application import Execution
from leornian.modules.execution.contracts import ProjectProgram
from leornian.modules.execution.environments import Environments
from leornian.modules.execution.portfolio_contracts import (
    PortfolioRun,
    PortfolioRunInput,
    PortfolioSnapshot,
)
from leornian.modules.identity.application import Identity
from leornian.modules.identity.infrastructure import PgIdentityStore
from leornian.modules.learning.portfolio import PortfolioService
from leornian.modules.learning.portfolio_contracts import snapshot_project
from leornian.modules.learning.portfolio_works import Works
from leornian.shared_kernel.errors import BusinessError


def _succeeded(case):
    return case.get("outcome") == "completed" and case.get("exit_code") == 0


def _result(row):
    command = row["example_input"]
    report = row["report"] or {}
    compilation = report.get("compilation")
    cases = report.get("cases", [])
    output = cases[0] if len(cases) == 1 else None
    status = row["status"]
    verified = None
    if status == "reported":
        completed = (
            (not compilation or _succeeded(compilation)) and output and _succeeded(output)
            and output.get("portfolio_data") is not None
        )
        status = "completed" if completed else "failed"
        if command["expected_stdout"] is not None:
            verified = bool(completed and output["stdout"] == command["expected_stdout"])
    return PortfolioRun(
        **{key: command[key] for key in PortfolioRunInput.model_fields},
        version_id=command["version_id"], created_at=row["created_at"],
        reported_at=row["reported_at"],
        environment=row["program_environment"], status=status,
        compilation=compilation, output=output, error_code=report.get("error_code"),
        verified=verified,
    )


class PortfolioRuns:
    def __init__(self, database):
        self.database = database

    @staticmethod
    def evidence_in(connection, actor, contributions):
        ids = [
            item["id"] for item in contributions
            if item.get("project_language") or item.get("local_snapshot")
        ]
        rows = Execution(connection).portfolio_runs(actor, ids, latest_only=True)
        latest = {result.version_id: result for result in map(_result, rows)}
        for item in contributions:
            run = latest.get(item["id"])
            if run and item.get("local_snapshot"):
                item["project_language"] = run.environment.language
            item.update(
                run_id=run.command_id if run else None,
                run_recorded_at=(run.reported_at or run.created_at) if run else None,
                run_status=run.status if run else None, verified=run.verified if run else None,
            )
        return contributions

    @staticmethod
    def review_receipt(connection, actor, version_id):
        rows = Execution(connection).portfolio_runs(actor, [version_id], latest_only=True)
        if not rows:
            return None
        run = _result(rows[0])
        if run.status in {"queued", "running"}:
            raise BusinessError("precondition_failed", "请等本版运行结束后再评阅。")
        # Keep the reproducible observation, without forwarding the learner's data file.
        return run.model_dump(mode="json", exclude={
            "initial_data": True, "output": {"portfolio_data"}, "compilation": {"portfolio_data"},
        })

    def list(self, token, version_id, *, draft_plan_id=None):
        with self.database.transaction(snapshot=True) as connection:
            actor = Identity(PgIdentityStore(connection)).authenticate(token)
            portfolio = PortfolioService(connection)
            if draft_plan_id:
                portfolio.current_draft(actor, draft_plan_id, version_id)
            else:
                portfolio.get_version(actor, version_id)
            rows = Execution(connection).portfolio_runs(actor, [version_id])
            return [_result(row) for row in rows]

    def snapshots(self, token, plan_id, work_id=None):
        with self.database.transaction(snapshot=True) as connection:
            actor = Identity(PgIdentityStore(connection)).authenticate(token)
            history = PortfolioService(connection).history(actor, plan_id, work_id)
            versions = {str(item.id): item.version for item in history.versions}
            return [
                PortfolioSnapshot(
                    command_id=row["command_id"], created_at=row["created_at"],
                    version=versions[row["version_id"]], verified=row["verified"],
                )
                for row in Execution(connection).portfolio_snapshots(actor, versions)
            ]

    def delivery(self, token, version_id, command_id):
        with self.database.transaction(snapshot=True) as connection:
            actor = Identity(PgIdentityStore(connection)).authenticate(token)
            work = PortfolioService(connection).get_version(actor, version_id)
            project = work.project or snapshot_project(work.local_files)
            if not project:
                raise BusinessError("precondition_failed", "本版没有可打包的受控工程。")
            row = Execution(connection).example(actor, command_id)
            if not row or row["example_input"].get("kind") != "portfolio" or (
                row["example_input"].get("version_id") != str(work.id)
            ):
                raise BusinessError("not_found", "找不到本版运行回执。")
            result = _result(row)
            if result.status != "completed" or result.verified is False:
                raise BusinessError("precondition_failed", "请选择成功运行的交付版本。")
            initial_data = self._restore(connection, actor, work, row["example_input"])
        delivery = io.BytesIO()
        with ZipFile(delivery, "w", compression=ZIP_DEFLATED) as archive:
            for item in project.files:
                archive.writestr("src/" + item.path, item.content)
            archive.writestr("input/data.txt", initial_data)
            archive.writestr("input/stdin.txt", result.stdin)
            archive.writestr("output/data.txt", result.output.portfolio_data)
            archive.writestr("output/stdout.txt", result.output.stdout)
            archive.writestr("receipt.json", json.dumps({
                "version_id": str(version_id), "version": work.version,
                "command_id": str(command_id), "entrypoint": project.entrypoint,
                "environment": result.environment.model_dump(mode="json"),
                "restore_from": row["example_input"].get("restore_from"),
                "expected_stdout": result.expected_stdout, "verified": result.verified,
            }, ensure_ascii=False, indent=2))
            archive.writestr("README.md", (
                f"# {work.title} · v{work.version}\n\n{work.content}\n\n"
                f"在本机课程环境 {result.environment.language} "
                f"{result.environment.runtime_version} "
                f"中导入 src 下的工程文件，入口为 {project.entrypoint}。"
                "使用 input/data.txt 初始化 /exports/data.txt，输入 input/stdin.txt，"
                "将标准输出与更新后的数据文件分别与 output 下的文件对照。"
                "具体环境和本次验证结果见 receipt.json。\n"
            ))
        return delivery.getvalue()

    @staticmethod
    def _restore(connection, actor, work, command):
        if not command.get("restore_from"):
            return command.get("initial_data") or ""
        row = Execution(connection).example(actor, command["restore_from"])
        if not row or row["example_input"].get("kind") != "portfolio":
            raise BusinessError("not_found", "找不到这一份运行数据。")
        run = _result(row)
        source = PortfolioService(connection).get_version(actor, run.version_id)
        if source.plan_id != work.plan_id or source.work_id != work.work_id:
            raise BusinessError("not_found", "找不到本课程的运行数据。")
        if run.status != "completed" or run.verified is False:
            raise BusinessError("precondition_failed", "请选择运行成功且校验未失败的快照。")
        return run.output.portfolio_data

    @staticmethod
    def _current(connection, actor, version_id, draft_plan_id=None):
        portfolio = PortfolioService(connection)
        work = (
            portfolio.current_draft(actor, draft_plan_id, version_id) if draft_plan_id
            else portfolio.get_version(actor, version_id, active=True)
        )
        if not draft_plan_id and work.local_files:
            Works(connection).require_version_link(actor, work)
            work = work.model_copy(update={"project": snapshot_project(work.local_files)})
        if not work.project:
            raise BusinessError("precondition_failed", "请先将工程文件保存为作品版本。")
        Gates(connection).require_no_exam(actor)
        return work

    def submit(self, token, version_id, data, *, draft_plan_id=None):
        from leornian.bootstrap.example_runs import ExampleRuns

        with self.database.transaction() as connection:
            actor = Identity(PgIdentityStore(connection, serialize_actor=True)).authenticate(token)
            execution = Execution(connection)
            command = {
                "kind": "portfolio", "version_id": str(version_id), **data.model_dump(mode="json"),
            }
            if draft_plan_id:
                command["draft_plan_id"] = str(draft_plan_id)
            work = self._current(connection, actor, version_id, draft_plan_id)
            existing = execution.example(actor, data.command_id)
            if existing:
                if existing["example_input"] != command:
                    raise BusinessError("idempotency_conflict", "本次运行已绑定其他内容。")
                return _result(existing)
            self._restore(connection, actor, work, command)
            choices = ExampleRuns.environments(connection, actor, {
                "kind": "node", "plan_id": work.plan_id,
                "expected_plan_revision": work.plan_revision,
            })
            release = choices.get(work.project.language)
            if not release:
                raise BusinessError("precondition_failed", "本课程对应的本机环境尚未就绪。")
            return _result(execution.enqueue_example(
                actor, Identity.digest(token), command, release.environment(),
            ))

    @staticmethod
    def authorize(connection, actor, row):
        command = row["example_input"]
        work = PortfolioRuns._current(
            connection, actor, UUID(command["version_id"]),
            UUID(command["draft_plan_id"]) if command.get("draft_plan_id") else None,
        )
        env = row["program_environment"]
        release = Environments(connection).require_release(
            actor, UUID(env["environment_release_id"]), profile="project-stdio.v1",
            language=work.project.language, runtime_version=env["runtime_version"],
            plan_id=work.plan_id, plan_revision=work.plan_revision,
        )
        if release.environment() != env:
            raise BusinessError("stale_version", "作品运行环境发生变化。")
        program = ProjectProgram(
            **env, files=work.project.files, entrypoint=work.project.entrypoint,
            inputs=[command["stdin"]],
        )
        return {
            "program": program,
            "portfolio_data": PortfolioRuns._restore(connection, actor, work, command),
        }, False
