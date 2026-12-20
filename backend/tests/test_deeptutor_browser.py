"""Opt-in: run the product shell against one disposable Leornian server."""

import os
import runpy
import socket
import subprocess
import threading
import time
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
import uvicorn
from psycopg.types.json import Jsonb
from test_composition_delivery import composition_provider
from test_composition_delivery import request as request_composition
from test_composition_directory import bfs_composition
from test_concept_gates import gate_setup as gate_setup
from test_dynamic_plans import document as route_document
from test_dynamic_plans import run as run_plan
from test_dynamic_plans import setup_planner as setup_planner
from test_dynamic_plans import submit as submit_plan
from test_goal_flow import event_id
from test_item_supply import document, finish, request_data, run_model
from test_item_supply import supply_setup as supply_setup
from test_learning_artifacts import introduce
from test_learning_artifacts import learning_setup as learning_setup
from test_material_consumers import consumer as consumer
from test_material_lifecycle import material_setup as material_setup
from test_material_processing_retrieval import rag as rag
from test_material_repreparations import reprepare_case as reprepare_case
from test_note_suggestions import note as note
from test_note_suggestions import suggestion
from test_teaching_delivery import drain
from test_tutor_runtime import calls

from leornian.bootstrap.material_consumers import binding_citations
from leornian.bootstrap.services import GoalWorkflow
from leornian.bootstrap.teaching_sessions import TeachingSessionWorkflow
from leornian.delivery.contracts import EventPayload
from leornian.delivery.events import Events
from leornian.entrypoints.api import create_app
from leornian.modules.learning.contracts import GoalInput
from leornian.modules.learning.material_contracts import MaterialBindingInput
from leornian.modules.tutor.contracts import TeachingFocus, TurnInput
from leornian.modules.tutor.teaching_session_contracts import OpenTeachingSession
from leornian.platform.config import Settings

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def workspace_home(tmp_path, monkeypatch):
    from deeptutor.events.event_bus import EventBus
    from deeptutor.multi_user import paths
    from deeptutor.services import config
    from deeptutor.services.path_service import PathService

    home = tmp_path / "workspace"
    home.mkdir()
    monkeypatch.setenv("DEEPTUTOR_HOME", str(home))
    monkeypatch.setenv("AUTH_ENABLED", "false")
    monkeypatch.setenv("DEEPTUTOR_SANDBOX_ALLOW_SUBPROCESS", "false")
    monkeypatch.setattr(config, "PROJECT_ROOT", home)
    monkeypatch.setattr(config.loader, "PROJECT_ROOT", home)
    monkeypatch.setattr(paths, "PROJECT_ROOT", home)
    monkeypatch.setattr(paths, "ADMIN_WORKSPACE_ROOT", home / "data")
    monkeypatch.setattr(paths, "SYSTEM_ROOT", home / "data/system")
    monkeypatch.setattr(paths, "USERS_ROOT", home / "data/users")
    monkeypatch.setattr(paths, "LEGACY_MULTI_USER_ROOT", home / "multi-user")
    PathService.reset_instance()
    EventBus.reset()
    try:
        yield home
    finally:
        EventBus.reset()
        PathService.reset_instance()


@contextmanager
def product_shell(app, workspace_home, session, tmp_path, *, first_run=False):
    if not first_run:
        (tmp_path / "owner").mkdir(exist_ok=True)
        (tmp_path / "owner/first-run.json").write_text('{"step":"complete"}', encoding="utf8")
    with socket.socket() as api:
        api.bind(("127.0.0.1", 0))
        with socket.socket() as web:
            web.bind(("127.0.0.1", 0))
            port = web.getsockname()[1]
        api_url = f"http://127.0.0.1:{api.getsockname()[1]}"
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                log_level="error",
                access_log=False,
                timeout_graceful_shutdown=2,
            )
        )
        thread = threading.Thread(target=server.run, kwargs={"sockets": [api]}, daemon=True)
        thread.start()
        env = {
            **os.environ,
            "LEORNIAN_API_URL": api_url,
            "LEORNIAN_DT_OWNER_TOKEN": session.token,
            "LEORNIAN_PROJECT_ROOT": str(ROOT),
            "LEORNIAN_DT_STATE": str(tmp_path / "owner"),
            "LEORNIAN_WORKSPACE_HOME": str(workspace_home),
            "LEORNIAN_WORKSPACE_KEY": (workspace_home / ".course-bridge-key").read_text().strip(),
            "LEORNIAN_RUNNER_LOCATION_FILE": str(tmp_path / "location.json"),
            "DT_TEST_ACTOR": str(session.actor.id),
            "DT_TEST_SHELL_PORT": str(port),
        }
        try:
            deadline = time.monotonic() + 15
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.05)
            assert server.started
            with httpx.Client(trust_env=False, timeout=5) as client:
                response = client.put(
                    api_url + "/api/settings/ui",
                    headers={"X-Leornian-Workspace": env["LEORNIAN_WORKSPACE_KEY"]},
                    json={"language": "zh"},
                )
                assert response.status_code == 200
            next_root = ROOT / ".local/upstream/DeepTutor-product/web"
            with subprocess.Popen(
                [
                    "node",
                    str(next_root / "node_modules/next/dist/bin/next"),
                    "start",
                    "--hostname",
                    "127.0.0.1",
                    "--port",
                    str(port),
                ],
                cwd=next_root,
                env={
                    **env,
                    "DEEPTUTOR_NEXT_DIST_DIR": os.getenv(
                        "DEEPTUTOR_NEXT_DIST_DIR", ".next-leornian",
                    ),
                    "BACKEND_PORT": api_url.rsplit(":", 1)[1],
                    "NEXT_PUBLIC_API_BASE": api_url,
                    "FRONTEND_PORT": str(port),
                    "DEEPTUTOR_AUTH_ENABLED": "false",
                    "NEXT_PUBLIC_AUTH_ENABLED": "false",
                },
                stdout=subprocess.DEVNULL,
            ) as process:
                try:
                    deadline = time.monotonic() + 25
                    with httpx.Client(trust_env=False, timeout=2) as client:
                        while time.monotonic() < deadline:
                            assert process.poll() is None, "Product frontend stopped during startup"
                            try:
                                reply = client.get(f"http://127.0.0.1:{port}/api/modules")
                                if reply.status_code == 200:
                                    break
                            except httpx.HTTPError:
                                pass
                            time.sleep(0.1)
                        else:
                            pytest.fail("The product frontend did not reach the merged API")
                    yield env
                finally:
                    process.terminate()
        finally:
            server.should_exit = True
            thread.join(6)


@pytest.mark.skipif(
    os.getenv("LEORNIAN_DT_BROWSER_TEST") != "1",
    reason="requires the product build",
)
def test_deeptutor_browser(
    supply_setup,
    learning_setup,
    reprepare_case,
    session,
    database,
    tmp_path,
    monkeypatch,
    workspace_home,
):
    case = reprepare_case
    artifact, _ = introduce(session, learning_setup)
    supply, bank_tutor, bank_settings, bank_plan, source = supply_setup
    first = supply.submit(session.token, bank_plan.id, str(uuid4()), request_data())
    finish(database, supply_setup, first, fail_role="ambiguity")
    child = supply.submit(
        session.token, bank_plan.id, str(uuid4()), request_data(predecessor_id=first.pack_id)
    )
    revised = document(source)
    revised["items"][2]["prompt"] = "Identify the counter update that belongs inside the loop."
    run_model(bank_tutor, bank_settings, child.run_id, revised)
    finish(database, supply_setup, child)
    supply.publish(session.token, child.pack_id)
    plan = case["plan"]
    conversation = case["tutor"].conversation(session.token, plan.goal_id)
    materials, candidate = case["materials"], case["candidate"]
    candidate_block = materials.blocks(
        session.token, candidate.document_id, candidate.revision, "teaching",
    ).blocks[0]
    materials.bind(session.token, str(uuid4()), MaterialBindingInput(
        goal_id=plan.goal_id, plan_id=plan.id, plan_revision=1, node_key="iteration",
        purpose="teaching", expected_binding_revision=0, refs=[candidate_block.ref],
    ))
    teaching = TeachingSessionWorkflow(database)
    for course, route, node in (
        (conversation.id, plan.id, "iteration"),
        (artifact.conversation_id, bank_plan.id, "loops"),
    ):
        teaching.command(
            session.token,
            course,
            OpenTeachingSession(
                client_action_id=uuid4(),
                expected_session_revision=0,
                action="open",
                mode="free_reading",
                focus=TeachingFocus(
                    kind="node",
                    plan_id=route,
                    expected_plan_revision=1,
                    node_key=node,
                ),
            ),
        )
    app = create_app(
        replace(
            case["author_settings"],
            material_storage_dir=str(tmp_path / "materials"),
            workspace_home=str(workspace_home),
            workspace_owner_file=str(tmp_path / "owner/workspace/identity.json"),
        )
    )
    submit_goal = GoalWorkflow.submit

    def deliver_local_goal(workflow, token, key, data):
        receipt = submit_goal(workflow, token, key, data)
        workflow.process_goal(event_id(database, receipt.job_id))
        return receipt

    monkeypatch.setattr(GoalWorkflow, "submit", deliver_local_goal)
    with product_shell(app, workspace_home, session, tmp_path) as env:
        subprocess.run(
            ["node", "apps/deeptutor/test-course.mjs"],
            cwd=ROOT,
            check=True,
            timeout=180,
            env={
                **env,
                "DT_TEST_CONVERSATION": str(conversation.id),
                "DT_TEST_DIRECTORY": str(tmp_path / "course"),
                "DT_TEST_OLD_PACK": str(first.pack_id),
                "DT_TEST_NEW_PACK": str(child.pack_id),
                "DT_TEST_ARTIFACT_CONVERSATION": str(artifact.conversation_id),
            },
        )


@pytest.mark.skipif(
    os.getenv("LEORNIAN_DT_BROWSER_TEST") != "1",
    reason="requires the product build",
)
def test_course_navigation_cache(reprepare_case, session, tmp_path, workspace_home, setup_planner):
    case = reprepare_case
    plan = case["plan"]
    conversation = case["tutor"].conversation(session.token, plan.goal_id)
    goals = GoalWorkflow(case["database"])
    pending = goals.submit(session.token, str(uuid4()), GoalInput(title="Planning without a route"))
    goals.process_goal(event_id(case["database"], pending.job_id))
    goal_id = goals.job(session.token, pending.job_id).result_ref
    assert goal_id
    planning_conversation = case["tutor"].conversation(session.token, goal_id)
    draft = submit_plan(setup_planner, session)
    run_plan(setup_planner, draft.run_id, route_document())
    _, _, draft_conversation = setup_planner
    settings = replace(
        case["author_settings"],
        material_storage_dir=str(tmp_path / "materials"),
        workspace_home=str(workspace_home),
        workspace_owner_file=str(tmp_path / "owner/workspace/identity.json"),
    )
    with product_shell(create_app(settings), workspace_home, session, tmp_path) as env:
        subprocess.run(
            ["node", "apps/deeptutor/test-course.mjs"],
            cwd=ROOT,
            check=True,
            timeout=90,
            env={
                **env,
                "DT_TEST_CONVERSATION": str(conversation.id),
                "DT_TEST_PLANNING_CONVERSATION": str(planning_conversation.id),
                "DT_TEST_DRAFT_CONVERSATION": str(draft_conversation.id),
                "DT_TEST_CACHE_PLAN": str(plan.id),
            },
        )


@pytest.mark.skipif(
    os.getenv("LEORNIAN_DT_BROWSER_TEST") != "1",
    reason="requires the product build",
)
def test_course_dialogue(learning_setup, consumer, session, tmp_path, workspace_home, monkeypatch):
    from deeptutor.api.routers import notebook
    from fastapi.testclient import TestClient
    from test_handbook import model_response, next_job, vote

    from leornian.bootstrap.handbook_jobs import HandbookJobs

    async def offline_summary(**_fields):
        yield "浏览器测试摘要"

    monkeypatch.setattr(
        notebook, "NotebookSummarizeAgent",
        lambda **_options: SimpleNamespace(stream_summary=offline_summary),
    )
    artifact, published = introduce(session, learning_setup)
    db = learning_setup["tutor"].database
    client = TestClient(create_app(learning_setup["settings"]))
    client.headers["Authorization"] = "Bearer " + session.token
    vote(client, published.turn_id)
    handbook_job = next_job(db, artifact.focus.plan_id)
    assert handbook_job
    HandbookJobs(db, learning_setup["settings"]).execute(
        handbook_job, httpx.MockTransport(
            lambda _: model_response("displayed practice", "先让学员预测循环输出。", node="loops"),
        ),
    )
    with learning_setup["tutor"].database.transaction() as connection:
        reported_calls = connection.execute(
            "UPDATE runtime.external_calls SET usage=%s "
            "WHERE run_id=%s AND status='result_recorded'",
            (
                Jsonb({"prompt_tokens": 100, "completion_tokens": 25, "total_tokens": 125,
                       "prompt_tokens_details": {"cached_tokens": 40}}),
                published.run_id,
            ),
        ).rowcount
        assert reported_calls > 0
        events = Events(connection)
        steps = events.thinking_steps(session.actor.id, [published.turn_id])[str(published.turn_id)]
        thought = next(step for step in steps if step.kind == "thinking")
        events.append(session.actor.id, "tutor.thinking", published.run_id, EventPayload(
            run_id=published.run_id, conversation_id=artifact.conversation_id,
            turn_id=published.turn_id,
            thinking_step=thought.model_copy(update={"id": uuid4()}),
            thinking_text="先确认循环边界。\n\n再选择一个容易验证的例子。",
        ))
    queued = learning_setup["tutor"].submit(
        session.token,
        artifact.conversation_id,
        str(uuid4()),
        TurnInput(text="Why does this loop stop?", focus=artifact.focus),
    )
    tutor, source_settings, source_course, materials, goal, version, *_ = consumer
    block = materials.blocks(
        session.token, version.document_id, version.revision, "teaching",
    ).blocks[0]
    binding = materials.bind(session.token, str(uuid4()), MaterialBindingInput(
        goal_id=goal.id, purpose="teaching", expected_binding_revision=0, refs=[block.ref],
    ))
    definition = bfs_composition()
    definition["components"].append({
        "id": "citation", "component": "SourceReference", "props": {
            "label": "Exact supplied paragraph",
            "citation": binding_citations([binding])[0].model_dump(mode="json"),
        },
    })
    cited_turn = request_composition(tutor, session, source_course)
    gateway, _, _ = composition_provider(source_settings, definition=definition)
    assert drain(tutor, source_settings, cited_turn, gateway, session.token).status == "accepted"

    def lose_review():
        raise httpx.ReadTimeout("No review response from the test provider")

    unfinished = request_composition(
        tutor, session, source_course, text="Could you show the traversal with two starting nodes?"
    )
    gateway, _, _ = composition_provider(
        source_settings, definition=definition, conflict=lose_review
    )
    drain(tutor, source_settings, unfinished, gateway, session.token)
    assert tutor.get(session.token, unfinished.run_id).status == "blocked_unknown"
    settings = replace(
        learning_setup["settings"],
        material_storage_dir=str(tmp_path / "materials"),
        workspace_home=str(workspace_home),
        workspace_owner_file=str(tmp_path / "owner/workspace/identity.json"),
    )
    with product_shell(create_app(settings), workspace_home, session, tmp_path) as env:
        subprocess.run(
            ["node", "apps/deeptutor/test-course.mjs"],
            cwd=ROOT,
            check=True,
            timeout=90,
            env={
                **env,
                "DT_TEST_CONVERSATION": str(artifact.conversation_id),
                "DT_TEST_DIALOGUE_TURN": str(published.turn_id),
                "DT_TEST_HANDBOOK_PLAN": str(artifact.focus.plan_id),
                "DT_TEST_DIALOGUE_TOKENS": str(125 * reported_calls),
                "DT_TEST_QUEUED_TURN": str(queued.turn_id),
                "DT_TEST_SOURCE_CONVERSATION": str(source_course.id),
                "DT_TEST_SOURCE_GOAL": str(goal.id),
                "DT_TEST_SOURCE_TEXT": block.text,
                "DT_TEST_UNKNOWN_TURN": str(unfinished.turn_id),
                "DT_TEST_UNKNOWN_RUN": str(unfinished.run_id),
            },
        )
    assert tutor.get(session.token, unfinished.run_id).status == "cancelled"
    assert calls(tutor.database, unfinished.run_id)[-1]["status"] == "unknown"


@pytest.mark.skipif(
    os.getenv("LEORNIAN_DT_BROWSER_TEST") != "1",
    reason="requires the product build",
)
def test_first_run_without_runner(database, session, tmp_path, workspace_home):
    bootstrap = tmp_path / "bootstrap"
    runpy.run_path(str(ROOT / "apps/desktop/package-native.py"))["stage_bootstrap"](bootstrap)
    settings = Settings(database_url=database.url,
                        workspace_owner_file=str(tmp_path / "owner/workspace/identity.json"))
    with product_shell(
        create_app(settings), workspace_home, session, tmp_path, first_run=True
    ) as env:
        subprocess.run(["node", "apps/deeptutor/test-first-run.mjs"], cwd=ROOT,
                       env={**env, "DT_TEST_BOOTSTRAP": str(bootstrap)}, check=True, timeout=150)


@pytest.mark.skipif(
    os.getenv("LEORNIAN_DT_BROWSER_TEST") != "1",
    reason="requires the product build",
)
def test_provider_course_service(database, session, tmp_path, workspace_home, monkeypatch):
    """Use the selected language provider directly and retain material model assignments."""
    settings = Settings(
        database_url=database.url,
        model_configuration_mode="user",
        workspace_owner_file=str(tmp_path / "owner/workspace/identity.json"),
    )
    submit_goal = GoalWorkflow.submit

    def deliver_local_goal(workflow, token, key, data):
        receipt = submit_goal(workflow, token, key, data)
        workflow.process_goal(event_id(database, receipt.job_id))
        return receipt

    monkeypatch.setattr(GoalWorkflow, "submit", deliver_local_goal)
    with product_shell(create_app(settings), workspace_home, session, tmp_path) as env:
        subprocess.run(
            ["node", "apps/deeptutor/test-course.mjs"],
            cwd=ROOT,
            check=True,
            timeout=125,
            env={**env, "DT_TEST_PROVIDER_FLOW": "1"},
        )


@pytest.mark.skipif(
    os.getenv("LEORNIAN_DT_BROWSER_TEST") != "1",
    reason="requires the product build",
)
def test_course_engine_settings_and_note_suggestions(note, session, tmp_path, workspace_home,
                                              monkeypatch):
    from deeptutor.multi_user.paths import get_admin_path_service
    from deeptutor.services.config.model_catalog import ModelCatalogService

    ModelCatalogService(get_admin_path_service().get_settings_file("model_catalog")).save({
        "connections": [{
            "id": "test-notes", "name": "Notes provider", "provider": "custom",
            "base_url": "http://127.0.0.1:9/v1", "api_key": "offline-notes-model",
        }],
        "services": {"llm": {
            "active_profile_id": "test-notes", "active_model_id": "test-notes",
            "profiles": [{
                "id": "test-notes", "name": "Notes", "binding": "custom",
                "api_key": "", "base_url": "", "models": [{
                    "id": "test-notes", "name": "Notes", "model": "notes-model",
                    "provider_ref": {"connection_id": "test-notes"},
                }],
            }],
        }},
    })
    _, _, worker = note
    original = type(worker).submit

    def submit_and_run(workflow, *args):
        receipt = original(workflow, *args)
        workflow.execute(receipt.id, httpx.MockTransport(
            lambda _: httpx.Response(200, json=suggestion()),
        ))
        return receipt

    monkeypatch.setattr(type(worker), "submit", submit_and_run)
    settings = replace(
        worker.settings, workspace_home=str(workspace_home),
        workspace_owner_file=str(tmp_path / "owner/workspace/identity.json"),
    )
    with product_shell(create_app(settings), workspace_home, session, tmp_path) as env:
        subprocess.run(
            ["node", "apps/deeptutor/test-course.mjs"],
            cwd=ROOT, check=True, timeout=125,
            env={**env, "DT_TEST_ENGINE_NOTES_FLOW": "1"},
        )
