import json
import os
import socket
import subprocess
import sys
import threading
import time
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4
from zipfile import ZipFile

import httpx
import pytest
import uvicorn
from test_execution_environments import claim, ready_engine, release_report
from test_generated_lessons import execute
from test_multilanguage_runner import engineering_release
from test_node_teaching_pacing import node_scene as node_scene
from test_note_suggestions import note as note
from test_note_suggestions import suggestion
from test_tutor_runtime import setup_tutor as setup_tutor
from test_web_browser import workspace_home as workspace_home
from test_workspace_models import saved_provider as saved_provider
from test_workspace_models import select_course_flash

from leornian.bootstrap.execution_environments import ExecutionEnvironmentWorkflow
from leornian.bootstrap.journey import JourneyWorkflow
from leornian.bootstrap.portfolio_review import PortfolioReviewWorkflow
from leornian.bootstrap.portfolio_runs import PortfolioRuns
from leornian.entrypoints.api import create_app
from leornian.modules.assessment.portfolio import PortfolioReviews
from leornian.modules.execution.contracts import (
    ProjectEnvironment,
    RunnerReport,
)
from leornian.modules.execution.environment_contracts import (
    EngineObservationInput,
    EnvironmentPreparationClaimInput,
    EnvironmentPreparationReport,
)
from leornian.modules.execution.environment_runtime import EnvironmentInstaller, engine_observation
from leornian.modules.learning.portfolio import PortfolioService


def _headers():
    return {"Idempotency-Key": str(uuid4())}


def test_tutor_edits_only_a_saved_selection_after_learner_decision(node_scene, note, workflow):
    client, _, worker = note
    root = f"/v1/plans/{node_scene[2]['plan_id']}/portfolio"
    source = "# 📔 private\nprint(23)"
    draft = client.post(root + "/draft", json={
        "node_key": "text", "plan_revision": 1, "parent_version_id": None,
        "title": "账本", "content": "未提交草稿",
        "project": {"language": "python", "entrypoint": "main.py", "files": [
            {"path": "main.py", "content": source},
            {"path": "private.py", "content": "do_not_send = True"},
        ]},
    }).json()
    url = root + "/draft/edits"
    request = {
        "draft_id": draft["id"], "path": "main.py", "id": str(uuid4()), "base_revision": 1,
        "start_offset": source.index("print"), "before_text": "print(23)",
        "instruction": "用变量代替固定金额", "allow_external": True,
    }
    assert client.post(url, json={**request, "allow_external": False}).status_code == 422
    assert client.post(url, json={**request, "start_offset": 0}).status_code == 409
    result = client.post(url, json=request)
    assert result.status_code == 202, result.text
    sent = []

    def provider(http_request):
        messages = json.loads(http_request.content)["messages"]
        assert "only the selected source" in messages[0]["content"]
        assert "never quoted string literals" in messages[0]["content"]
        sent.append(messages[-1]["content"])
        return httpx.Response(200, json=suggestion("print(balance)"))

    worker.execute(UUID(request["id"]), httpx.MockTransport(provider))
    assert len(sent) == 1 and "private" not in sent[0] and "do_not_send" not in sent[0]
    path = f"{root}/draft/{draft['id']}/edits"
    proposal, = client.get(path).json()
    assert proposal["replacement"] == "print(balance)" and proposal["accepted"] is None
    assert client.get(root + "/draft").json() == draft
    decision = url + "/" + request["id"] + "?accept=true"
    assert client.put(decision, headers={
        "Authorization": f"Bearer {workflow.create_session('Other').token}",
    }).status_code == 404
    updated = client.put(decision).json()
    assert updated["revision"] == 2 and updated["id"] != draft["id"]
    assert updated["project"]["files"][0]["content"] == "# 📔 private\nprint(balance)"
    assert updated["assistance"] == "ai_assisted" and client.put(decision).json() == updated
    assert client.get(root).json()["versions"] == []
    assert client.post(url, json={**request, "id": str(uuid4())}).status_code == 409


@pytest.mark.parametrize("node_scene,filename,original", [
    ({}, "essay.md", "A quiet walk"),
    ("python-standard.v1", "main.py", "print(23)"),
], indirect=["node_scene"])
def test_review_uses_selected_local_snapshot_and_only_runs_projects(
    node_scene, database, session, saved_provider, tmp_path, filename, original,
):
    _, _, focus, *_ = node_scene
    client, catalog, settings = saved_provider
    catalog.update(select_course_flash)
    folder = tmp_path / "article"
    folder.mkdir()
    path = folder / filename
    path.write_text(original)
    work = client.post("/v1/host/open", json={"path": str(folder)}).json()
    root = f"/v1/works/{work['id']}"
    link = {"plan_id": focus["plan_id"], "plan_revision": 1, "node_key": focus["node_key"]}
    assert client.put(root + "/links", json=link).is_success
    file = client.get(f"/v1/host/works/{work['id']}/file?path={filename}").json()
    saved = client.post(root + "/versions", headers=_headers(), json={
        "link": link, "parent_version_id": None, "expected_revision": 0,
        "title": "Local lesson", "content": filename,
        "local_revisions": {filename: file["revision"]},
    }).json()
    path.write_text("later change")
    url = f"/v1/portfolio/versions/{saved['id']}"
    command = {"command_id": str(uuid4()), "expected_stdout": "23\n"}
    if filename.endswith(".py"):
        assert saved["runner_language"] == "python"
        envs = ExecutionEnvironmentWorkflow(database)
        ready_engine(envs)
        preparation = claim(envs)
        release = envs.report(preparation.job_id, release_report(preparation))
        queued = client.post(url + "/runs", json=command)
        assert queued.status_code == 202, queued.text
        journey = JourneyWorkflow(database)
        run = journey.claim(
            "local-runner", [ProjectEnvironment(**release.environment())], portfolio_data=True,
        )
        assert run.program.files[0].content == original
        journey.report(run.job_id, RunnerReport(claim_token=run.claim_token, cases=[{
            "exit_code": 0, "outcome": "completed", "stdout": "23\n", "stderr": "",
            "portfolio_data": "",
        }]))
    else:
        assert not saved["runner_language"]
        assert client.post(url + "/runs", json=command).status_code == 409
    requested = client.post(url + "/review", headers=_headers(), json={"level": "stage"})
    assert requested.is_success, requested.text
    reviews = PortfolioReviewWorkflow(database, settings)
    with database.transaction() as conn:
        record = PortfolioReviews(conn).for_run(session.actor, UUID(requested.json()["run_id"]))
        role = reviews.role(conn, session.actor, record, [])
        current = json.loads(role.messages[-1]["content"])
        assert current["current"]["local_files"] == {filename: original}
        assert ("execution_receipt" in current) == bool(saved["runner_language"])
        reviews.apply(conn, session.actor, record, json.dumps({
            "summary": "已核对", "next_step": "继续", "checks": [{
                "index": 1, "verdict": "met", "evidence": original, "feedback": "已核对原文",
            }],
        }))
        result = PortfolioReviews(conn).latest(session.actor, UUID(saved["id"]), "stage")["result"]
        assert result["status"] == "accepted"
        assert len(result["checks"]) == (2 if saved["runner_language"] else 1)
        assert result["checks"][0]["source_file"] == filename
    assert client.request("DELETE", root + "/links", json=link).is_success
    assert client.post(url + "/runs", json={"command_id": str(uuid4())}).status_code == 409
    assert path.read_text() == "later change"


@pytest.mark.parametrize("node_scene", ["python-standard.v1"], indirect=True)
def test_draft_cas_and_verified_run_are_scoped_to_saved_files(
    node_scene, database, session, workflow,
):
    client, _, focus, _, tutor, settings = node_scene
    root = f"/v1/plans/{focus['plan_id']}/portfolio"
    draft = {
        "node_key": "text", "plan_revision": 1, "parent_version_id": None,
        "title": "账本", "content": "说明", "assistance": "ai_assisted",
        "project": {"language": "python", "entrypoint": "main.py", "files": [
            {"path": "main.py", "content": "from ledger import total\nprint(total)"},
            {"path": "ledger.py", "content": "total = 23"},
        ]},
    }
    draft_url = root + "/draft"
    assert client.get(draft_url).json() is None
    first = client.post(draft_url, json=draft)
    assert first.status_code == 200, first.text
    assert first.json()["revision"] == 1
    assert client.post(draft_url, json=draft).json() == first.json()
    draft["content"] = "本地演示"
    assert client.post(draft_url, json=draft).status_code == 409
    assert client.post(draft_url, json={**draft, "expected_revision": 1}).json()["revision"] == 2
    assert client.get(draft_url).json()["content"] == draft["content"]
    other = {"Authorization": f"Bearer {workflow.create_session('Other learner').token}"}
    assert client.get(draft_url, headers=other).status_code == 404
    invalid = {**draft["project"], "entrypoint": "dir/../main.py"}
    assert client.post(draft_url, json={**draft, "project": invalid}).status_code == 422
    draft_id = client.get(draft_url).json()["id"]
    version = client.post(root + "/versions", json=draft, headers=_headers()).json()
    assert client.get(draft_url).json() is None
    assert client.get(f"{draft_url}/{draft_id}/runs").status_code == 409
    path = f"/v1/portfolio/versions/{version['id']}"
    command = {"command_id": str(uuid4()), "expected_stdout": "23\n", "initial_data": "private"}
    runs = path + "/runs"
    assert client.post(runs, json=command).status_code == 409
    envs = ExecutionEnvironmentWorkflow(database)
    ready_engine(envs)
    work = claim(envs)
    release = envs.report(work.job_id, release_report(work))
    queued = client.post(runs, json=command)
    assert queued.status_code == 202, queued.text
    assert client.post(runs, json=command).json() == queued.json()
    assert client.post(runs, json={**command, "stdin": "x"}).status_code == 409
    assert client.get(runs, headers=other).status_code == 404
    journey = JourneyWorkflow(database)
    environments = [ProjectEnvironment(**release.environment())]
    assert journey.claim("old-runner", environments) is None
    run = journey.claim("isolated-runner", environments, portfolio_data=True)
    assert run.portfolio_data == "private"
    assert [item.path for item in run.program.files] == ["main.py", "ledger.py"]
    assert "expected_stdout" not in run.model_dump_json()
    report = RunnerReport(claim_token=run.claim_token, cases=[{
        "exit_code": 0, "outcome": "completed", "stdout": "23\n", "stderr": "",
        "portfolio_data": "private-snapshot",
    }])
    journey.report(run.job_id, report)
    journey.report(run.job_id, report)
    saved, = client.get(runs).json()
    assert saved["verified"] and saved["version_id"] == version["id"]
    with database.transaction(snapshot=True) as connection:
        contributions = PortfolioService(connection).contributions(
            session.actor, UUID(focus["plan_id"]), 1,
        )
        evidence, = PortfolioRuns.evidence_in(connection, session.actor, contributions)
        assert evidence["verified"] and evidence["file_count"] == 2
        assert evidence["run_id"] == UUID(command["command_id"])
        assert evidence["run_recorded_at"] >= evidence["created_at"]
    review = client.post(path + "/review", json={"level": "stage"}, headers=_headers()).json()
    assert review["execution_command_id"] == command["command_id"]
    sent, = execute(tutor, settings, UUID(review["run_id"]), {
        "summary": "核对通过", "next_step": "测试空账本",
        "checks": [{
            "index": 1, "verdict": "met", "evidence": "print(total)", "feedback": "输出总额",
        }],
    })
    payload = json.loads(sent["messages"][-1]["content"])
    assert payload["execution_receipt"]["verified"]
    assert "private" not in str(payload)
    result = client.get(path + "/review").json()
    assert result["status"] == "accepted"
    assert result["checks"][0]["source_file"] == "main.py"
    assert result["checks"][0]["source_line"] == 2
    assert not workflow.snapshot(session.token).node_progress

    next_draft = {**draft, "parent_version_id": version["id"], "node_key": "name"}
    draft_id = client.post(draft_url, json=next_draft).json()["id"]
    draft_runs = f"{draft_url}/{draft_id}/runs"
    assert client.post(draft_runs, json={**command, "command_id": str(uuid4())}).status_code == 202
    pending = journey.claim("isolated-runner", environments, portfolio_data=True)
    assert pending.program.files[1].content == "total = 23"
    assert client.post(draft_url, json={
        **next_draft, "title": "新草稿", "expected_revision": 1,
    }).is_success
    journey.report(pending.job_id, report.model_copy(update={"claim_token": pending.claim_token}))
    assert client.get(draft_runs).status_code == 409
    assert client.get(runs).json() == [saved]
    assert client.get(path + "/review").json() == result


MAIN = """import java.nio.file.*;
import java.util.*;
class Main {
    public static void main(String[] args) throws Exception {
        Path file = Path.of("/exports/data.txt");
        List<String> entries = new ArrayList<>();
        for (String line : Files.readAllLines(file)) entries.add(Ledger.upgrade(line));
        String action = new Scanner(System.in).nextLine();
        if (action.equals("fail")) {
            Files.writeString(file, "partial");
            throw new IllegalStateException("write failed");
        }
        if (!action.equals("balance")) entries.add(Ledger.upgrade(action));
        Files.write(file, entries);
        System.out.println(entries.stream().mapToInt(Ledger::cents).sum());
    }
}
"""
LEGACY = """class Ledger {
    static String upgrade(String line) { return line; }
    static int cents(String line) { return Integer.parseInt(line.split(",")[1]); }
}
"""
UPGRADE = """class Ledger {
    static String upgrade(String line) { return line.startsWith("v2,") ? line : "v2," + line; }
    static int cents(String line) { return Integer.parseInt(line.split(",")[2]); }
}
"""


@pytest.fixture
def java_controller(node_scene, database, tmp_path, request):
    settings = replace(node_scene[-1], runner_token=str(uuid4()))
    runtime = engineering_release("java")
    envs = ExecutionEnvironmentWorkflow(database)
    envs.observe_engine(EngineObservationInput(**engine_observation()))
    work = envs.claim(EnvironmentPreparationClaimInput(runner_id="local-docker"))
    assert work.requirement.language == "java"
    release = envs.report(work.job_id, EnvironmentPreparationReport(
        claim_token=work.claim_token,
        **{key: runtime[key] for key in (
            "outcome", "runtime_version", "image_id", "image_ids", "toolchains", "verification",
        )},
    ))
    cache = tmp_path / "runner"
    EnvironmentInstaller(cache).register_release(release.model_dump(mode="json"))
    stop = tmp_path / "stop"
    controller = Path(__file__).parents[2] / "services" / "runner" / "controller.py"
    with socket.socket() as api:
        api.bind(("127.0.0.1", 0))
        address = f"http://127.0.0.1:{api.getsockname()[1]}"
        # Browser scenarios already run the workspace lifespan on the product shell's loop.
        # This companion serves only the isolated controller's execution API.
        lifespan = "off" if "workspace_home" in request.fixturenames else "auto"
        server = uvicorn.Server(uvicorn.Config(
            create_app(settings), log_level="error", lifespan=lifespan,
        ))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [api]}, daemon=True)
        thread.start()
        try:
            with subprocess.Popen([sys.executable, str(controller)], env={
                **os.environ, "LEORNIAN_RUNNER_API": address,
                "LEORNIAN_RUNNER_CACHE_DIRECTORY": str(cache),
                "LEORNIAN_RUNNER_LOCATION_FILE": str(tmp_path / "location.json"),
                "LEORNIAN_RUNNER_TOKEN": settings.runner_token,
                "LEORNIAN_RUNNER_STOP_FILE": str(stop),
            }) as process:
                try:
                    yield process
                finally:
                    stop.touch()
                    try:
                        process.wait(timeout=30)
                    except subprocess.TimeoutExpired:
                        process.terminate()
        finally:
            server.should_exit = True
            thread.join(timeout=10)


@pytest.mark.skipif(os.getenv("LEORNIAN_TEST_DOCKER") != "1", reason="Needs the local Java image")
@pytest.mark.parametrize("node_scene", ["java-standard.v1"], indirect=True)
def test_java_household_ledger_upgrades_data_recovers_and_reproduces(node_scene, java_controller):
    client, _, focus, *_ = node_scene
    root = f"/v1/plans/{focus['plan_id']}/portfolio/versions"

    def save(source, parent=None):
        response = client.post(root, headers=_headers(), json={
            "node_key": "name" if parent else "text", "plan_revision": 1,
            "title": "家庭记账", "content": "金额单位为分", "parent_version_id": parent,
            "project": {"language": "java", "entrypoint": "Main.java", "files": [
                {"path": "Main.java", "content": MAIN}, {"path": "Ledger.java", "content": source},
            ]},
        })
        assert response.status_code == 200, response.text
        return response.json()["id"]

    def run(version, stdin, expected, restore=None):
        url = f"/v1/portfolio/versions/{version}/runs"
        command = {
            "command_id": str(uuid4()), "stdin": stdin + "\n", "expected_stdout": expected,
            "restore_from": restore,
        }
        queued = client.post(url, json=command)
        assert queued.status_code == 202, queued.text
        deadline = time.monotonic() + 90
        while True:
            result = client.get(url).json()[0]
            if result["status"] not in {"queued", "running"}:
                break
            assert java_controller.poll() is None and time.monotonic() < deadline, result
            time.sleep(0.45)
        assert result["compilation"]["exit_code"] == 0, result
        assert result["command_id"] == command["command_id"] and result["version_id"] == version
        return result

    old = save(LEGACY)
    credit = run(old, "工资,12345", "12345\n")
    assert credit["verified"], credit
    current = save(UPGRADE, old)
    diff = client.get(f"/v1/portfolio/versions/{current}/changes?base_id={old}").json()
    assert "v2/src/Ledger.java" in diff and "Main.java" not in diff
    debit = run(current, "餐费,-2200", "10145\n", credit["command_id"])
    assert debit["verified"]
    assert debit["output"]["portfolio_data"] == "v2,工资,12345\nv2,餐费,-2200\n"
    failure = run(current, "fail", "10145\n", debit["command_id"])
    assert failure["status"] == "failed" and "portfolio_data" not in failure["output"]
    assert failure["output"]["exit_code"] == 1, failure
    assert "IllegalStateException: write failed" in failure["output"]["stderr"], failure
    assert client.post(f"/v1/portfolio/versions/{current}/runs", json={
        "command_id": str(uuid4()), "restore_from": failure["command_id"],
    }).status_code == 409
    recovered = run(current, "balance", "10145\n", debit["command_id"])
    assert recovered["verified"] and recovered["output"] == debit["output"]
    reproduced = run(current, "餐费,-2200", "10145\n", credit["command_id"])
    assert reproduced["verified"] and reproduced["output"] == debit["output"]
    snapshots = client.get(f"/v1/plans/{focus['plan_id']}/portfolio/snapshots").json()
    assert [row["version"] for row in snapshots] == [2, 2, 2, 1]
    url = f"/v1/portfolio/versions/{current}/runs"
    assert client.get(f"{url}/{credit['command_id']}/delivery").status_code == 404
    delivery = client.get(f"{url}/{debit['command_id']}/delivery")
    with ZipFile(BytesIO(delivery.content)) as bundle:
        assert bundle.read("src/Ledger.java").decode() == UPGRADE
        assert bundle.read("input/data.txt").decode() == "工资,12345\n"
        assert bundle.read("input/stdin.txt").decode() == "餐费,-2200\n"
        assert bundle.read("output/stdout.txt").decode() == "10145\n"
        assert bundle.read("output/data.txt").decode() == reproduced["output"]["portfolio_data"]
        assert json.loads(bundle.read("receipt.json"))["version_id"] == current
