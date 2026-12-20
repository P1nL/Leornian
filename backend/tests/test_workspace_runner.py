import asyncio
import json
import os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
from deeptutor.core.context import UnifiedContext
from deeptutor.runtime.stream_bus import StreamBus
from test_execution_environments import ready_engine, release_report, request

from leornian.bootstrap.execution_environments import ExecutionEnvironmentWorkflow
from leornian.bootstrap.journey import JourneyWorkflow
from leornian.bootstrap.workspace_runs import WorkspaceGrant, WorkspaceRuns
from leornian.entrypoints.workspace_exec import WorkspacePythonTool, install_workspace_execution
from leornian.modules.execution.contracts import ExecutionVerificationInput, RunnerReport
from leornian.modules.execution.environment_contracts import EnvironmentPreparationClaim
from leornian.modules.execution.program_contracts import ProjectEnvironment
from leornian.modules.identity.application import Identity


def _claim_workspace_preparation(database, session, demand):
    # The Runner's global FIFO may start with a different learner's course environment.
    assert demand.plan_id is None and demand.requirement.recipe_id == "python-standard.v1"
    assert demand.decision == "allow" and demand.status == "queued"
    with database.transaction() as connection:
        row = connection.execute(
            "UPDATE execution.environment_preparation_jobs j SET status='preparing',"
            "phase='downloading',runner_id='offline-environment-test',claim_token=%s,"
            "lease_until=now()+interval '90 seconds' FROM execution.environment_demands d "
            "WHERE j.actor_id=%s AND j.demand_id=%s AND j.status='queued' "
            "AND d.id=j.demand_id AND d.actor_id=j.actor_id AND d.decision='allow' "
            "AND d.requirement_revision=j.requirement_revision "
            "AND d.decision_revision=j.decision_revision "
            "RETURNING j.id AS job_id,j.claim_token,j.demand_id,"
            "j.requirement_revision,j.requirement",
            (uuid4(), session.actor.id, demand.id),
        ).fetchone()
        assert row is not None
        connection.execute(
            "UPDATE execution.environment_demands SET status='preparing' WHERE id=%s",
            (demand.id,),
        )
        return EnvironmentPreparationClaim(**row)


@pytest.fixture
def bound(database, session, tmp_path):
    owner = tmp_path / "identity.json"
    owner.write_text(json.dumps({"actor": str(session.actor.id)}))
    permission = owner.with_name("chat-runner.json")
    permission.write_text(json.dumps({"actor": str(session.actor.id),
                                      "session_digest": Identity.digest(session.token),
                                      "grant_id": str(uuid4())}))
    service = ExecutionEnvironmentWorkflow(database)
    ready_engine(service)
    demand = request(service, session, "python-standard.v1")
    work = _claim_workspace_preparation(database, session, demand)
    report = release_report(work)
    if os.getenv("LEORNIAN_TEST_DOCKER") == "1":
        from test_multilanguage_runner import engineering_release
        real = engineering_release("python")
        report = report.model_copy(update={
            key: real[key]
            for key in ("image_id", "image_ids", "runtime_version", "toolchains", "verification")
        })
    release = service.report(work.job_id, report)
    assert release and release.demand_id == demand.id
    return owner, release


def test_no_model_supplied_scope_or_host_shell():
    tool = WorkspacePythonTool()
    assert not asyncio.run(tool.execute(code="print(1)", _scope={"actor": "another"})).success
    assert "shell" not in {field.name for field in tool.get_definition().parameters}


@pytest.mark.parametrize("surface", ["chat", "immersive_reading", "note"])
def test_conversation_dispatch_returns_the_original_ungraded_receipt(
    database, session, workflow, bound, surface, monkeypatch,
):
    owner, release = bound
    journey = JourneyWorkflow(database, workspace_owner_file=owner)
    ctx = UnifiedContext(
        session_id=str(uuid4()),
        active_capability="immersive_reading" if surface == "immersive_reading" else None,
    )
    ctx.runtime.turn_id = str(uuid4())
    if surface == "note":
        ctx.metadata["note_document_id"] = "test-note"
    elif surface == "immersive_reading":
        ctx.metadata.update(immersive_reading_mode=True, reading_material_id="test-material")
    monkeypatch.setattr("deeptutor.agents.loop.pipeline.get_llm_config",
                        lambda: SimpleNamespace(binding="openai", model="offline"))
    install_workspace_execution(database, SimpleNamespace(workspace_owner_file=owner))
    pipeline = AgenticChatPipeline()
    code = 'print(int(input()) * 3)'

    async def dispatch():
        return await pipeline._dispatch_tool_calls(
            context=ctx, stream=StreamBus(), iteration_index=1,
            tool_calls=[{"id": "example", "name": "exec",
                         "arguments": json.dumps({"code": code, "stdin": "14\n"})}],
        )

    async def run():
        pipeline._exec_enabled = await pipeline._exec_allowed(ctx)
        assert "exec" in pipeline._compose_enabled_tools(ctx)
        task = asyncio.create_task(dispatch())
        runtime = ProjectEnvironment(**release.environment())
        for _ in range(90):
            job = await asyncio.to_thread(journey.claim, "workspace-test", [runtime])
            if job or task.done():
                break
            await asyncio.sleep(.1)
        assert job and job.program.files[0].content == code, task.result() if task.done() else None
        assert journey.verify_execution(job.job_id, ExecutionVerificationInput(
            claim_token=job.claim_token,
        ))["allowed"]
        if os.getenv("LEORNIAN_TEST_DOCKER") == "1":
            monkeypatch.syspath_prepend(str(Path(__file__).parents[2] / "services/runner"))
            from runner_runtime.stdio import execute_stdio
            _, cases = await asyncio.to_thread(execute_stdio, job.program.model_dump(mode="json"),
                                               release.model_dump(mode="json"))
        else:
            cases = [{"outcome": "completed", "exit_code": 0, "stdout": "42\n", "stderr": ""}]
        journey.report(job.job_id, RunnerReport(claim_token=job.claim_token, cases=cases))
        result = await task
        assert json.loads(result.tool_messages[0]["content"])["stdout"] == "42\n"
        assert result.tool_metadata_by_id["example"]["command_id"]
        replay = await dispatch()
        assert replay.tool_metadata_by_id == result.tool_metadata_by_id
        assert journey.claim("no-repeat", [runtime]) is None
        ctx.active_capability = "research"
        assert not await pipeline._exec_allowed(ctx)
        assert "没有本机执行许可" in (await dispatch()).tool_messages[0]["content"]
        ctx.active_capability = "chat"
        ctx.runtime.turn_id = ""
        ctx.metadata.update(source="cron", turn_id="scheduled")
        assert not await pipeline._exec_allowed(ctx)

    asyncio.run(run())
    assert not workflow.snapshot(session.token).execution_progress


def test_revocation_while_running_keeps_late_results_out_of_chat(database, bound):
    owner, release = bound
    grant = WorkspaceGrant.read(owner)
    runs = WorkspaceRuns(database, owner)
    command = runs.submit(grant, "session", "turn", "print(1)", "")
    journey = JourneyWorkflow(database, workspace_owner_file=owner)
    job = journey.claim("workspace-revoke", [ProjectEnvironment(**release.environment())])
    owner.with_name("chat-runner.json").unlink()
    assert not journey.verify_execution(job.job_id, ExecutionVerificationInput(
        claim_token=job.claim_token,
    ))["allowed"]
    journey.report(job.job_id, RunnerReport(claim_token=job.claim_token, cases=[
        {"outcome": "completed", "exit_code": 0, "stdout": "1\n", "stderr": ""},
    ]))
    with database.transaction() as connection:
        row = connection.execute(
            "SELECT status,report FROM execution.jobs WHERE example_input->>'command_id'=%s",
            (str(command),),
        ).fetchone()
    assert row["status"] == "expired" and "late_receipt" in row["report"]
