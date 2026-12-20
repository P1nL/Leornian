"""Exercise the workspace with a disposable project, learner, and product server."""

import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from test_web_browser import ROOT, product_shell
from test_web_browser import workspace_home as workspace_home
from test_workspace_models import saved_provider as saved_provider
from test_workspace_models import select_course_flash

from leornian.entrypoints.api import create_app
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
def test_work_approval_browser(
    database, workspace_home, session, tmp_path, saved_provider, monkeypatch,
):
    """Only the model is scripted. Use the actual socket, permissions and host file tools."""
    from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
    from openai.types.chat import ChatCompletionChunk

    client, catalog, settings = saved_provider
    catalog.update(select_course_flash)
    project = tmp_path / "project"
    project.mkdir()
    path = project / "main.py"
    path.write_text("print(25)\n", encoding="utf8", newline="\n")
    requests = []

    async def provider(**kwargs):
        index = len(requests)
        requests.append(index)
        if index % 2 == 0:
            action = {
                "action": "edit", "path": "main.py", "original": "print(25)",
                "text": f"print({26 + index // 2})",
            }
            delta = {"role": "assistant", "tool_calls": [{
                "id": "call_" + uuid4().hex, "index": 0, "type": "function",
                "function": {"name": "local_work", "arguments": json.dumps(action)},
            }]}
            reason = "tool_calls"
        else:
            delta = {"role": "assistant", "content": f"已核对第 {index // 2 + 1} 次操作的回执。"}
            reason = "stop"

        async def chunks():
            for part, finish in ((delta, None), ({}, reason)):
                yield ChatCompletionChunk(
                    id="chatcmpl-test", created=1, model=kwargs["model"],
                    object="chat.completion.chunk",
                    choices=[{"index": 0, "delta": part, "finish_reason": finish}],
                )

        return chunks()

    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=provider)))
    monkeypatch.setattr(AgenticChatPipeline, "_build_openai_client", lambda self: fake)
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
