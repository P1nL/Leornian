"""Exercise the workspace with a disposable project, learner, and product server."""

import json
import os
import subprocess
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
from zipfile import ZipFile

import httpx
import pytest
from test_concept_gates import gate_setup as gate_setup
from test_concept_gates import practice, prepare
from test_dt_model_protocols import responses_result, responses_user_texts, sse_response
from test_goal_flow import event_id
from test_item_supply import finish, run_model
from test_item_supply import supply_setup as supply_setup
from test_node_teaching_pacing import node_scene as node_scene
from test_portfolio_projects import LEGACY, MAIN, UPGRADE
from test_portfolio_projects import java_controller as java_controller
from test_target_results import course, goal
from test_tutor_runtime import setup_tutor as setup_tutor
from test_web_browser import ROOT, product_shell
from test_web_browser import workspace_home as workspace_home
from test_workspace_models import saved_provider as saved_provider
from test_workspace_models import select_course_flash

from leornian.agent_runtime.gateway import ChatCompletionsGateway
from leornian.agent_runtime.loop import AgentLoop
from leornian.bootstrap.portfolio_review import PortfolioReviewWorkflow
from leornian.bootstrap.tutor import TutorWorkflow
from leornian.entrypoints.api import create_app
from leornian.modules.learning.contracts import GoalInput
from leornian.modules.tutor.contracts import PlanningInput
from leornian.platform.config import Settings


@pytest.mark.skipif(
    os.getenv("LEORNIAN_DT_BROWSER_TEST") != "1",
    reason="requires the product build",
)
def test_work_drawer(database, workspace_home, session, tmp_path):
    project = tmp_path / "local-work"
    project.mkdir()
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    (project / "main.py").write_text("print(1)\n", encoding="utf8", newline="\n")
    (project / "表格.csv").write_text('item,count\n"one,two",2\n', encoding="utf8")
    owner = tmp_path / "owner/workspace/identity.json"
    settings = Settings(
        database_url=database.url,
        workspace_home=str(workspace_home),
        workspace_owner_file=str(owner),
    )
    with product_shell(create_app(settings), workspace_home, session, tmp_path) as env:
        subprocess.run(
            ["node", "apps/web/test-works.mjs"],
            cwd=ROOT,
            check=True,
            env={**env, "DT_TEST_PROJECT": str(project)},
            timeout=180,
        )
    assert Path(project, "main.py").read_text(encoding="utf8") == "print(4)\n"


@pytest.mark.skipif(
    os.getenv("LEORNIAN_DT_BROWSER_TEST") != "1",
    reason="requires the product build",
)
def test_work_across_courses(workspace_home, session, tmp_path, node_scene, workflow, setup_tutor):
    client, _, _, first, _, source = node_scene
    tutor, original, _ = setup_tutor
    submitted = workflow.submit(session.token, str(uuid4()), GoalInput(title="Reading input"))
    workflow.process_goal(event_id(tutor.database, submitted.job_id))
    goal = workflow.job(session.token, submitted.job_id).result_ref
    second = tutor.conversation(session.token, goal)
    route = tutor.submit_plan(
        session.token, second.id, str(uuid4()), PlanningInput(text="Plan", expected_revision=0),
    )
    run_model(tutor, original, route.run_id, {
        "title": "Reading input", "summary": "Practise with the same text.",
        "assumptions": ["The learner knows basic syntax."],
        "nodes": [{"key": "read", "title": "Read", "objective": "Read a file.",
                   "estimated_minutes": 5}],
    })
    plan = next(item for item in workflow.snapshot(session.token).plans if item.goal_id == goal)
    tutor.confirm_plan(session.token, plan.id, 1)
    settings = replace(
        source, workspace_home=str(workspace_home),
        workspace_owner_file=str(tmp_path / "owner/workspace/identity.json"),
    )
    original = client.post("/v1/works", headers={"Idempotency-Key": str(uuid4())},
                           json={"title": "输入边界"}).json()
    with product_shell(create_app(settings), workspace_home, session, tmp_path) as env:
        subprocess.run(
            ["node", "apps/web/test-work-courses.mjs"], cwd=ROOT, check=True, timeout=180,
            env={**env, "DT_TEST_FIRST": str(first.id), "DT_TEST_SECOND": str(second.id)},
        )
    catalog = client.get("/v1/works").json()
    linked = next(row for row in catalog if row["id"] == original["id"])
    assert len(linked["links"]) == 3
    assert len({item["plan_id"] for item in linked["links"]}) == 2
    assert len(catalog) == 2
    versions = client.get(f"/v1/works/{linked['id']}/versions").json()
    assert [row["version"] for row in versions] == [2, 1]
    assert versions[0]["parent_version_id"] == versions[1]["id"]


@pytest.mark.skipif(
    os.getenv("LEORNIAN_DT_BROWSER_TEST") != "1",
    reason="requires the product build",
)
def test_local_manuscript_review(
    database, workspace_home, session, tmp_path, node_scene, saved_provider, workflow, monkeypatch,
):
    client, catalog, settings = saved_provider
    catalog.update(select_course_flash)
    folder = tmp_path / "问候练习"
    folder.mkdir()
    manuscript = folder / "短文.md"
    manuscript.write_text("# 问候\n旧稿", encoding="utf8", newline="\n")
    work = client.post("/v1/host/open", json={"path": str(folder)}).json()
    sent = []
    request = PortfolioReviewWorkflow.request

    def respond(wire):
        sent.append(json.loads(wire.content))
        opinion = {
            "summary": "本版已写明问候内容。", "next_step": "尝试另一种问候语。",
            "checks": [{
                "index": 1, "verdict": "met", "evidence": "屏幕上显示「你好」。",
                "feedback": "明确了显示内容。",
            }],
        }
        return sse_response({
            "type": "response.completed", "response": responses_result(json.dumps(opinion)),
        })

    def process_review(self, token, version_id, level, key):
        review = request(self, token, version_id, level, key)
        gateway = ChatCompletionsGateway(settings, httpx.MockTransport(respond))
        AgentLoop(TutorWorkflow(database, settings), gateway).run(review.run_id)
        return self.get(token, version_id, level)

    monkeypatch.setattr("leornian.agent_runtime.gateway.resolve_destination", lambda *_: "1.1.1.1")
    monkeypatch.setattr(PortfolioReviewWorkflow, "request", process_review)
    with product_shell(create_app(settings), workspace_home, session, tmp_path) as env:
        subprocess.run(
            ["node", "apps/web/test-work-courses.mjs"], cwd=ROOT, check=True, timeout=180,
            env={**env, "DT_TEST_FIRST": str(node_scene[3].id),
                 "DT_TEST_MANUSCRIPT": str(manuscript)},
        )
    wire, = sent
    text, = responses_user_texts(wire)
    payload = json.loads(text)
    assert payload["current"]["local_files"] == {"短文.md": "# 问候\n屏幕上显示「你好」。"}
    assert "execution_receipt" not in payload
    assert manuscript.read_text(encoding="utf8") == "外部编辑产生的新稿"
    version, = client.get(f"/v1/works/{work['id']}/versions").json()
    review = client.get(f"/v1/portfolio/versions/{version['id']}/review").json()
    assert review["status"] == "accepted" and review["execution_command_id"] is None
    assert not workflow.snapshot(session.token).node_progress


@pytest.mark.skipif(
    os.getenv("LEORNIAN_DT_BROWSER_TEST") != "1" or os.getenv("LEORNIAN_TEST_DOCKER") != "1",
    reason="requires the product build and the Java runner image",
)
@pytest.mark.parametrize("node_scene", ["java-standard.v1"], indirect=True)
def test_local_java_snapshot(
    workspace_home, session, tmp_path, node_scene, java_controller, saved_provider,
):
    client, _, settings = saved_provider
    folder = tmp_path / "本地记账"
    folder.mkdir()
    files = {"Main.java": MAIN, "Ledger.java": UPGRADE}
    for name, source in files.items():
        (folder / name).write_text(source, encoding="utf8", newline="\n")
    work = client.post("/v1/host/open", json={"path": str(folder)}).json()
    target = tmp_path / "local-delivery.zip"
    with product_shell(create_app(settings), workspace_home, session, tmp_path) as env:
        subprocess.run(
            ["node", "apps/web/test-work-courses.mjs"], cwd=ROOT, check=True, timeout=300,
            env={**env, "DT_TEST_FIRST": str(node_scene[3].id), "DT_TEST_DELIVERY": str(target),
                 "DT_TEST_LOCAL_LEDGER": str(folder)},
        )
    assert java_controller.poll() is None
    assert (folder / "Ledger.java").read_text(encoding="utf8") == "// 外部改稿"
    assert (folder / "Main.java").read_text(encoding="utf8") == "// 交付前改稿"
    version, = client.get(f"/v1/works/{work['id']}/versions").json()
    result, = client.get(f"/v1/portfolio/versions/{version['id']}/runs").json()
    assert result["verified"] and result["compilation"]["exit_code"] == 0
    assert result["output"]["exit_code"] == 0
    with ZipFile(target) as bundle:
        for name, source in files.items():
            assert bundle.read(f"src/{name}").decode() == source
        assert bundle.read("input/stdin.txt").decode() == "工资,12345\n"
        assert bundle.read("output/stdout.txt") == b"12345\n"
        assert bundle.read("output/data.txt").decode() == "v2,工资,12345\n"
        assert json.loads(bundle.read("receipt.json"))["version_id"] == version["id"]


@pytest.mark.skipif(
    os.getenv("LEORNIAN_DT_BROWSER_TEST") != "1" or os.getenv("LEORNIAN_TEST_DOCKER") != "1",
    reason="requires the product build and the Java runner image",
)
@pytest.mark.parametrize("node_scene", ["java-standard.v1"], indirect=True)
def test_work_java_upgrade(workspace_home, session, tmp_path, node_scene, java_controller):
    client, _, _, course, _, source = node_scene
    settings = replace(
        source, workspace_home=str(workspace_home),
        workspace_owner_file=str(tmp_path / "owner/workspace/identity.json"),
    )
    target = tmp_path / "delivery.zip"
    with product_shell(create_app(settings), workspace_home, session, tmp_path) as env:
        subprocess.run(
            ["node", "apps/web/test-work-courses.mjs"], cwd=ROOT, check=True, timeout=660,
            env={**env, "DT_TEST_FIRST": str(course.id), "DT_TEST_DELIVERY": str(target),
                 "DT_TEST_SOURCES": json.dumps([MAIN, LEGACY, UPGRADE])},
        )
    assert java_controller.poll() is None
    work, = client.get("/v1/works").json()
    second, first = client.get(f"/v1/works/{work['id']}/versions").json()
    assert second["parent_version_id"] == first["id"]
    runs = client.get(f"/v1/portfolio/versions/{second['id']}/runs").json()
    repeated, restored, failure, debit = runs
    assert failure["output"]["exit_code"] == 1
    assert "IllegalStateException: write failed" in failure["output"]["stderr"]
    assert "portfolio_data" not in failure["output"]
    assert restored["restore_from"] == debit["command_id"]
    assert repeated["restore_from"] == debit["restore_from"]
    assert restored["output"] == debit["output"] == repeated["output"]
    with ZipFile(target) as bundle:
        assert bundle.read("src/Ledger.java").decode() == UPGRADE
        assert bundle.read("input/data.txt").decode() == "工资,12345\n"
        assert bundle.read("output/stdout.txt") == b"10145\n"
        assert bundle.read("output/data.txt").decode() == "v2,工资,12345\nv2,餐费,-2200\n"
        assert json.loads(bundle.read("receipt.json"))["version_id"] == second["id"]


def scripted_provider(monkeypatch, steps, schemas=None):
    from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
    from openai.types.chat import ChatCompletionChunk

    requests = []

    async def provider(**kwargs):
        index = len(requests)
        requests.append(deepcopy(kwargs["messages"]))
        if schemas is not None:
            schemas.append(deepcopy(kwargs.get("tools")))
        step = steps[index]
        if callable(step):
            receipts = [row for row in requests[-1] if row["role"] == "tool"]
            step = step(json.loads(receipts[-1]["content"]))
        if isinstance(step, (dict, list)):
            batch = step if isinstance(step, list) else [step]
            delta = {"role": "assistant", "tool_calls": [{
                "id": "call_" + uuid4().hex, "index": i, "type": "function",
                "function": {"name": "local_work", "arguments": json.dumps(action)},
            } for i, action in enumerate(batch)]}
            reason = "tool_calls"
        else:
            delta = {"role": "assistant", "content": step}
            reason = "stop"

        async def chunks():
            for part, finish_reason in ((delta, None), ({}, reason)):
                yield ChatCompletionChunk(
                    id="chatcmpl-test", created=1, model=kwargs["model"],
                    object="chat.completion.chunk",
                    choices=[{"index": 0, "delta": part, "finish_reason": finish_reason}],
                )

        return chunks()

    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=provider)))
    monkeypatch.setattr(AgenticChatPipeline, "_build_openai_client", lambda self: fake)
    return requests


@pytest.mark.skipif(
    os.getenv("LEORNIAN_DT_BROWSER_TEST") != "1",
    reason="requires the product build",
)
def test_work_picker_resumes_without_sending_device_path(
    workspace_home, session, tmp_path, saved_provider, monkeypatch,
):
    client, catalog, settings = saved_provider
    catalog.update(select_course_flash)
    folder = tmp_path / "private-parent" / "project"
    folder.mkdir(parents=True)
    (folder / "main.py").write_bytes(b"print(65)\n")
    requests = scripted_provider(monkeypatch, [{"action": "open"}, "已打开所选项目。"])
    with product_shell(create_app(settings), workspace_home, session, tmp_path) as env:
        subprocess.run(
            ["node", "apps/web/test-work-actions.mjs"], cwd=ROOT, check=True, timeout=210,
            env={**env, "DT_TEST_PROJECT": str(folder), "DT_TEST_PICKER": "1"},
        )
    assert len(requests) == 2
    assert "private-parent" not in json.dumps(requests)
    work, = client.get("/v1/works").json()
    assert work["title"] == folder.name
    tool, = [row for row in requests[-1] if row["role"] == "tool"]
    assert json.loads(tool["content"])["work_id"] == work["id"]


@pytest.mark.skipif(
    os.getenv("LEORNIAN_DT_BROWSER_TEST") != "1",
    reason="requires the product build",
)
def test_work_approval_browser(
    database, workspace_home, session, tmp_path, saved_provider, monkeypatch,
):
    """Only the model is scripted. Use the actual socket, permissions and host file tools."""
    client, catalog, settings = saved_provider
    catalog.update(select_course_flash)
    project = tmp_path / "project"
    project.mkdir()
    path = project / "main.py"
    path.write_text("print(25)\n", encoding="utf8", newline="\n")
    steps = []
    for i in range(3):
        steps.extend([{
            "action": "edit", "path": "main.py", "original": "print(25)",
            "text": f"print({26 + i})",
        }, f"已核对第 {i + 1} 次操作的回执。"])
    requests = scripted_provider(monkeypatch, steps)
    work = client.post("/v1/host/open", json={"path": str(project)}).json()
    wait = os.getenv("LEORNIAN_TEST_LONG_WAIT") == "1"
    with product_shell(create_app(settings), workspace_home, session, tmp_path) as env:
        subprocess.run(
            ["node", "apps/web/test-work-actions.mjs"],
            cwd=ROOT, check=True, timeout=420 if wait else 180,
            env={**env, "DT_TEST_PROJECT": str(project)},
        )
    assert len(requests) == 6
    assert path.read_text(encoding="utf8") == "print(25)\n"
    with database.transaction(snapshot=True) as connection:
        rows = connection.execute(
            "SELECT status FROM execution.work_operations WHERE actor_id=%s AND work_id=%s "
            "ORDER BY created_at", (session.actor.id, work["id"]),
        ).fetchall()
        if wait:
            first = connection.execute(
                "SELECT answered_at-created_at AS elapsed,status FROM runtime.user_waits "
                "WHERE actor_id=%s ORDER BY created_at LIMIT 1", (session.actor.id,),
            ).fetchone()
            assert first and first["elapsed"].total_seconds() >= 180
            print("Real approval wait:", first)
    assert [row["status"] for row in rows] == ["completed", "declined", "declined"]


@pytest.mark.skipif(
    os.getenv("LEORNIAN_DT_BROWSER_TEST") != "1",
    reason="requires the product build",
)
def test_work_selection_and_file_context(
    workspace_home, session, tmp_path, saved_provider, monkeypatch,
):
    client, catalog, settings = saved_provider
    catalog.update(select_course_flash)
    project = tmp_path / "project"
    project.mkdir()
    path = project / "main.py"
    path.write_bytes("# 🦉\r\nprint(36)\r\n".encode())
    (project / "other.py").write_text("print(40)\n", encoding="utf8")
    requests = scripted_provider(monkeypatch, [
        "作品级答复。", "文件级答复。", "选区答复。\n\n```python\nprint(37)\n```",
        "已接续选区讨论。",
    ])
    work = client.post("/v1/host/open", json={"path": str(project)}).json()
    with product_shell(create_app(settings), workspace_home, session, tmp_path) as env:
        subprocess.run(
            ["node", "apps/web/test-work-actions.mjs"], cwd=ROOT, check=True, timeout=200,
            env={**env, "DT_TEST_PROJECT": str(project), "DT_TEST_SELECTION": "1"},
        )
    assert len(requests) == 4
    assert "print(36)" not in json.dumps(requests[0])
    assert "print(36)" in json.dumps(requests[1])
    assert "print(40)" not in json.dumps(requests[2])
    assert "print(37)" in json.dumps(requests[3])
    assert path.read_bytes() == "# 🦉\r\nprint(38)\r\n".encode()
    assert client.get("/v1/works").json()[0]["id"] == work["id"]


@pytest.mark.skipif(
    os.getenv("LEORNIAN_DT_BROWSER_TEST") != "1",
    reason="requires the product build",
)
def test_work_prefix_and_identity(
    workspace_home, session, tmp_path, saved_provider, monkeypatch, workflow,
):
    client, catalog, settings = saved_provider
    catalog.update(select_course_flash)
    project = tmp_path / "project"
    project.mkdir()
    path = project / "main.py"
    path.write_text("# start\n" * 100 + "print(21)\n", encoding="utf8", newline="\n")
    (project / "other.py").write_text("print(9000)", encoding="utf8")
    tools = []
    requests = scripted_provider(
        monkeypatch, [f"文件回合 {i} 已完成。" for i in range(1, 5)], tools,
    )
    work = client.post("/v1/host/open", json={"path": str(project)}).json()
    second = workflow.create_session("Second learner")
    with product_shell(create_app(settings), workspace_home, session, tmp_path) as env:
        subprocess.run(
            ["node", "apps/web/test-work-actions.mjs"], cwd=ROOT, check=True, timeout=240,
            env={**env, "DT_TEST_PROJECT": str(project), "DT_TEST_PREFIX": "1",
                 "DT_TEST_OWNER_FILE": str(settings.workspace_owner_file),
                 "DT_TEST_SECOND_ACTOR": str(second.actor.id)},
        )
    assert len(requests) == 4
    assert tools[0] and all(item == tools[0] for item in tools)
    for previous, current in zip(requests, requests[1:], strict=False):
        assert current[:len(previous)] == previous
    print("Stable prefix message counts", [len(row) for row in requests])
    combined = json.dumps(requests[-1], ensure_ascii=False)
    assert combined.count("print(21)") == 1 and "print(9000)" not in combined
    assert "delta" in combined and "42" in combined
    assert path.read_text(encoding="utf8").endswith("print(42)\n")
    assert not client.get(f"/v1/host/works/{work['id']}/file?path=main.py").is_success


@pytest.mark.skipif(
    os.getenv("LEORNIAN_DT_BROWSER_TEST") != "1",
    reason="requires the product build",
)
@pytest.mark.parametrize("supply_setup", [course(
    {**goal("Iteration", "concept"), "definition_id": "concept.application",
     "definition_version": "1"}, goal("Boundary", "concept", "supervise"),
)], indirect=True)
def test_work_gate_and_learning_record(
    database, workspace_home, session, tmp_path, supply_setup, request, saved_provider, monkeypatch,
):
    import test_concept_gates

    monkeypatch.setattr(
        test_concept_gates, "finish", lambda *args: finish(*args, covered_targets=["Iteration"]),
    )
    gate_setup = request.getfixturevalue("gate_setup")
    gates, _, (_, tutor, _, plan, _) = gate_setup
    practice(session, gate_setup)
    gate = prepare(database, session, gate_setup)
    conversation = tutor.conversation(session.token, plan.goal_id)
    client, catalog, settings = saved_provider
    catalog.update(select_course_flash)
    project = tmp_path / "CountProject"
    project.mkdir()
    file = project / "main.py"
    file.write_text("print(403)  # fixture_marker\n", encoding="utf8")
    work = client.post("/v1/host/open", json={"path": str(project)}).json()
    links = f"/v1/works/{work['id']}/links"
    link = {"plan_id": str(plan.id), "plan_revision": 1, "node_key": "loops"}
    assert client.put(links, json=link).status_code == 200
    edit = {"action": "edit", "path": "main.py", "original": "print(403)"}
    steps = [
        {**edit, "text": "print(0)"}, "此次未修改。",
        {**edit, "text": "print(404)"}, "已按约定更新工程。",
        "考核提交后，已恢复作品协作。",
    ]
    requests = scripted_provider(monkeypatch, steps)
    with product_shell(create_app(settings), workspace_home, session, tmp_path) as env:
        subprocess.run(
            ["node", "apps/web/test-work-actions.mjs"], cwd=ROOT, check=True, timeout=300,
            env={**env, "DT_TEST_PROJECT": str(project), "DT_TEST_GATE": str(gate.id),
                 "DT_TEST_CID": str(conversation.id), "DT_TEST_PLAN": str(plan.id),
                 "DT_TEST_REVISION": str(plan.latest.id)},
        )
    assert gates.view(session.token, gate.id).gate.status == "passed"
    assert len(requests) == len(steps)
    assert file.read_text(encoding="utf8") == "print(404)  # fixture_marker\n"
    with database.transaction(snapshot=True) as conn:
        rows = conn.execute(
            "SELECT id,status FROM execution.work_operations WHERE actor_id=%s "
            "AND work_id=%s ORDER BY created_at", (session.actor.id, work["id"]),
        ).fetchall()
    assert [row["status"] for row in rows] == ["declined", "completed"]
    receipt_ids = {str(row["id"]) for row in rows}
    url = f"/v1/plan-revisions/{plan.latest.id}/learning-profile"
    profile = client.get(url).json()
    assert "fixture_marker" not in json.dumps(profile)
    linked = [
        (dimension["dimension"], item["source"]) for node in profile["nodes"]
        for dimension in node["dimensions"] for item in dimension["evidence"]
        if item["receipt_id"] in receipt_ids
    ]
    assert linked == [("collaboration", "portfolio")] * 2
    assert client.request("DELETE", links, json=link).is_success
    updated = client.get(url).text
    assert not any(receipt in updated for receipt in receipt_ids)


@pytest.mark.skipif(
    os.getenv("LEORNIAN_DT_BROWSER_TEST") != "1" or os.getenv("LEORNIAN_TEST_HOST") != "1",
    reason="requires a Windows host and the product build",
)
def test_running_work_resume(
    database, workspace_home, session, tmp_path, saved_provider, monkeypatch,
):
    client, catalog, settings = saved_provider
    catalog.update(select_course_flash)
    project = tmp_path / "project"
    project.mkdir()
    (project / "main.py").write_text("print(25)\n", encoding="utf8")
    steps = [
        {"action": "terminal", "text": "Write-Output 'started'; Start-Sleep -Seconds 100"},
        "停止结果已记录。",
    ]
    requests = scripted_provider(monkeypatch, steps)
    work = client.post("/v1/host/open", json={"path": str(project)}).json()
    with product_shell(create_app(settings), workspace_home, session, tmp_path) as env:
        subprocess.run(
            ["node", "apps/web/test-work-actions.mjs"], cwd=ROOT, check=True, timeout=220,
            env={**env, "DT_TEST_PROJECT": str(project), "DT_TEST_RESUME": "1"},
        )
    assert len(requests) == 2
    with database.transaction(snapshot=True) as connection:
        rows = connection.execute(
            "SELECT operation,status,result->>'stdout' AS stdout FROM execution.work_operations "
            "WHERE actor_id=%s AND work_id=%s", (session.actor.id, work["id"]),
        ).fetchall()
    assert len(rows) == 1 and rows[0]["status"] == "cancelled"
    assert rows[0]["stdout"].strip() == "started"


@pytest.mark.skipif(
    os.getenv("LEORNIAN_DT_BROWSER_TEST") != "1" or os.getenv("LEORNIAN_TEST_HOST") != "1",
    reason="requires the product build, a Windows host, Git and a JDK",
)
def test_work_java_host(
    database, workspace_home, session, tmp_path, saved_provider, monkeypatch,
):
    client, catalog, settings = saved_provider
    catalog.update(select_course_flash)
    project = tmp_path / "Ledger"
    source = (
        "class Main { public static void main(String[] args) { "
        "System.out.println(12345 + 2200); } }\n"
    )
    check = {"action": "terminal", "text": "javac Main.java; java Main"}

    def explain(receipt):
        assert receipt["stdout"].strip() == "14545" and receipt["exit_code"] == 0
        return (
            "javac 将 Main.java 编译为 Main.class 字节码，java Main 启动虚拟机并运行入口。"
            f"本机输出 {receipt['stdout'].strip()}，退出码为 {receipt['exit_code']}。"
            "能成功退出只说明程序执行完了。支出后余额应该增加还是减少？"
        )

    def verify(receipt):
        assert receipt["stdout"].strip() == "10145" and receipt["exit_code"] == 0
        return f"新一次执行得到 {receipt['stdout'].strip()} 分，符合你先前给出的扣减预期。"

    steps = [
        {"action": "create", "path": str(project)},
        {"action": "write", "path": "Main.java", "text": source},
        {"action": "write", "path": ".gitignore", "text": "*.class\n"},
        "工程文件已写入。",
        {"action": "git_init"},
        {"action": "git_commit", "paths": ["Main.java", ".gitignore"], "text": "Add ledger"},
        "已读取 Git 回执。",
        check,
        explain,
        {"action": "edit", "path": "Main.java", "original": "12345 + 2200",
         "text": "10145"},
        "已保留原式。应怎样计算所有支出，而非写死一个结果？",
        {"action": "edit", "path": "Main.java", "original": "12345 + 2200",
         "text": "12345 - 2200"},
        check,
        verify,
        {"action": "terminal", "text": "Write-Output 'started'; Start-Sleep -Seconds 45"},
        "已核对停止回执。",
    ]
    requests = scripted_provider(monkeypatch, steps)
    with product_shell(create_app(settings), workspace_home, session, tmp_path) as env:
        subprocess.run(
            ["node", "apps/web/test-work-actions.mjs"],
            cwd=ROOT, check=True, timeout=300,
            env={**env, "DT_TEST_PROJECT": str(project), "DT_TEST_ENGINEERING": "1"},
        )
    assert len(requests) == len(steps)
    file = project / "Main.java"
    assert "12345 - 2200" in file.read_text(encoding="utf8")
    assert "12345 + 2200" in subprocess.check_output(
        ["git", "show", "HEAD:Main.java"], cwd=project, text=True,
    )
    work, = client.get("/v1/works").json()
    base = f"/v1/works/{work['id']}/versions"
    version, = client.get(base).json()
    snapshot = client.get(f"{base}/{version['id']}").json()
    assert snapshot["git_commit"] == subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=project, text=True,
    ).strip()
    assert snapshot["git_changes"] == ["Main.java"]
    assert snapshot["local_files"]["Main.java"] == file.read_text(encoding="utf8")
    with database.transaction(snapshot=True) as connection:
        rows = connection.execute(
            "SELECT operation,status,result->>'stdout' AS stdout FROM execution.work_operations "
            "WHERE actor_id=%s ORDER BY created_at", (session.actor.id,),
        ).fetchall()
    assert [row["operation"] for row in rows] == [
        step["action"] for step in steps if isinstance(step, dict)
    ]
    assert [row["status"] for row in rows] == ["completed"] * 6 + [
        "declined", "completed", "completed", "cancelled",
    ]
    assert [row["stdout"].strip() for row in rows if row["operation"] == "terminal"] == [
        "14545", "10145", "started",
    ]
