import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient
from test_deeptutor_browser import workspace_home as workspace_home
from test_dt_model_protocols import responses_result, sse_response
from test_generated_lessons import lesson_setup as lesson_setup
from test_item_supply import authored_reply, blind, document, request_data, review
from test_item_supply import supply_setup as supply_setup
from test_material_lifecycle import material_setup as material_setup
from test_material_processing_retrieval import prepare
from test_material_processing_retrieval import rag as rag
from test_tutor_runtime import setup_tutor as setup_tutor

from leornian.agent_runtime.contracts import Receipt, RoleSpec
from leornian.agent_runtime.gateway import ChatCompletionsGateway
from leornian.agent_runtime.loop import AgentLoop
from leornian.agent_runtime.repository import Runs
from leornian.agent_runtime.usage_view import call_usage
from leornian.bootstrap.automatic_supply import AutomaticSupply
from leornian.bootstrap.item_supply import ItemSupply
from leornian.bootstrap.material_calls import consume_material_call, prepare_material_call
from leornian.bootstrap.material_search import MaterialSearchWorkflow
from leornian.bootstrap.portfolio_review import PortfolioReviewWorkflow
from leornian.bootstrap.tutor import TutorWorkflow
from leornian.entrypoints.api import create_app
from leornian.modules.identity.application import Identity
from leornian.modules.item_bank.supply_contracts import REVIEW_ROLES
from leornian.modules.knowledge.retrieval_contracts import MaterialSearchInput
from leornian.modules.tutor.deliveries import Deliveries
from leornian.platform.config import Settings
from leornian.platform.model_contracts import CHAT_ROLES, ModelConnectionInput
from leornian.platform.models import UserModels
from leornian.platform.workspace_models import _chat_parameters, _language
from leornian.shared_kernel.errors import BusinessError
from leornian.vendor.deeptutor.model_wire import chat_payload


@pytest.fixture
def saved_provider(database, session, workspace_home, tmp_path):
    from deeptutor.multi_user.paths import get_admin_path_service
    from deeptutor.services.config.model_catalog import ModelCatalogService

    owner = tmp_path / "owner.json"
    owner.write_text(f'{{"actor":"{session.actor.id}"}}', encoding="utf-8")
    settings = Settings(
        database_url=database.url,
        model_configuration_mode="user",
        workspace_home=str(workspace_home),
        workspace_owner_file=str(owner),
    )
    client = TestClient(create_app(settings))
    client.headers["Authorization"] = "Bearer " + session.token
    catalog = ModelCatalogService(get_admin_path_service().get_settings_file("model_catalog"))
    catalog.save({
        "connections": [{
            "id": "shared", "name": "Shared provider", "provider": "openai",
            "base_url": "https://api.openai.com/v1", "api_format": "openai_responses",
            "api_key": "offline-key-original",
            "service_overrides": {
                "embedding": {"enabled": True, "binding": "custom"},
                "ocr": {"enabled": True, "binding": "chat_completions"},
                "rerank": {
                    "enabled": True, "binding": "cohere_v2", "base_url": "https://rerank.example/v2",
                },
            },
        }],
    })
    return client, catalog, settings


def test_course_uses_saved_default_language_model_without_a_course_profile(
    database, session, workflow, saved_provider,
):
    client, catalog, settings = saved_provider
    assert not client.get("/v1/tutor/availability").json()["ready"]

    def choose(current):
        current["services"]["llm"].update(
            active_profile_id="language", active_model_id="first",
            profiles=[{
                "id": "language", "name": "Language", "binding": "openai",
                "base_url": "", "api_key": "", "models": [
                    {
                        "id": "first", "name": "First", "model": "first-language",
                        "context_window_tokens": 8192, "max_output_tokens": 1024,
                        "reasoning_effort": "low", "provider_ref": {"connection_id": "shared"},
                    },
                    {
                        "id": "second", "name": "Second", "model": "second-language",
                        "provider_ref": {"connection_id": "shared"},
                    },
                ],
            }],
        )

    catalog.update(choose)
    assert client.get("/v1/tutor/availability").json() == {
        "ready": True, "reason": "ready", "protocol": "openai_responses",
    }
    config = client.get("/v1/model-configuration").json()
    assert config["connections"] == config["profiles"] == config["mappings"] == []

    other = workflow.create_session("Other learner")
    other_availability = client.get(
        "/v1/tutor/availability", headers={"Authorization": "Bearer " + other.token},
    )
    assert not other_availability.json()["ready"]
    actor = session.actor
    with database.transaction() as db:
        models = UserModels(db, settings)
        before = models.binding(actor, "tutor.v1")
        assert {models.binding(actor, role)["model"] for role in CHAT_ROLES} == {"first-language"}
        assert "offline-key-original" not in repr(before)
        resolved = models.resolve_chat(actor, before)
        assert resolved.model_api_key == "offline-key-original"
        assert (resolved.model_context_tokens, resolved.model_max_output_tokens) == (8192, 1024)
        assert resolved.model_reasoning_effort == "low"

    catalog.update(lambda current: current["services"]["llm"].update(active_model_id="second"))
    with database.transaction() as db:
        models = UserModels(db, settings)
        with pytest.raises(BusinessError, match="Frozen model configuration changed"):
            models.resolve_chat(actor, before)
        switched = models.binding(actor, "tutor.v1")
        assert switched["catalog_model_id"] == "second"
        resolved = models.resolve_chat(actor, switched)
        assert resolved.model_name == "second-language"
        assert resolved.model_capacity_source == "workspace-planning-budget"

    catalog.update(lambda current: current["services"]["llm"].update(active_model_id="first"))

    def rotate(current):
        current["connections"][0].update(
            api_key="offline-key-rotated", base_url="https://gateway.example/v1",
        )

    catalog.update(rotate)
    with database.transaction() as db:
        models = UserModels(db, settings)
        with pytest.raises(BusinessError, match="Frozen model configuration changed"):
            models.resolve_chat(actor, before)
        after = models.binding(actor, "tutor.v1")
        assert after["catalog_model_id"] == before["catalog_model_id"]
        assert after["workspace_provider_id"] == before["workspace_provider_id"]
        resolved = models.resolve_chat(actor, after)
        assert resolved.model_base_url == "https://gateway.example/v1"
        assert resolved.model_api_key == "offline-key-rotated"
    catalog.update(lambda current: current.update(connections=[]))
    assert not client.get("/v1/tutor/availability").json()["ready"]
    with database.transaction() as db, pytest.raises(BusinessError, match="语言模型"):
        UserModels(db, settings).binding(actor, "tutor.v1")


@pytest.mark.parametrize(("effort", "thinking"), [("", "enabled"), ("none", "disabled")])
def test_deepseek_responses_uses_default_thinking_and_respects_explicit_off(effort, thinking):
    connection = ModelConnectionInput(
        label="DeepSeek", protocol="openai_responses", base_url="https://api.deepseek.com/v1",
        region="custom", api_key="offline-provider-key",
    )
    parameters, _, _ = _chat_parameters(
        {"model": "deepseek-flash", "reasoning_effort": effort}, connection,
    )
    assert parameters.thinking == thinking


def select_course_flash(current):
    current["connections"][0].update(
        base_url="https://api.deepseek.com", provider="deepseek", api_format="auto",
    )
    current["services"]["llm"].update(
        active_profile_id="lang", active_model_id="flash", profiles=[{
            "id": "lang", "name": "Language", "binding": "deepseek", "models": [{
                "id": "flash", "name": "Flash", "model": "deepseek-flash",
                "provider_ref": {"connection_id": "shared"}, "reasoning_effort": "high",
                "course_reasoning_efforts": {
                    "planner.v1": "none", "delivery_review.v1": "max",
                    "item_author.v1": "none", "item_blind.v1": "low", "item_review.v1": "max",
                },
            }],
        }],
    )


def test_portfolio_uses_workspace_evaluation_channel_at_dispatch(
    database, session, saved_provider, lesson_setup, monkeypatch,
):
    monkeypatch.setattr("leornian.agent_runtime.gateway.resolve_destination", lambda *_: "1.1.1.1")
    client, catalog, settings = saved_provider
    tutor, _, plan, *_ = lesson_setup
    tutor.confirm_plan(session.token, plan.id, 1)

    def choose(current):
        current["services"]["llm"].update(
            active_profile_id="lang", active_model_id="selected", profiles=[{
                "id": "lang", "name": "Language", "binding": "openai", "models": [{
                    "id": "selected", "name": "Selected", "model": "gpt-6.1-sol",
                    "provider_ref": {"connection_id": "shared"}, "reasoning_effort": "high",
                    "context_window_tokens": 1000000, "max_output_tokens": 4096,
                }],
            }],
        )

    catalog.update(choose)
    version = client.post(f"/v1/plans/{plan.id}/portfolio/versions", json={
        "plan_revision": 1, "node_key": "paths", "parent_version_id": None,
        "title": "路径清单", "content": "列出所有直接子项",
    }, headers={"Idempotency-Key": str(uuid4())}).json()
    reviews = PortfolioReviewWorkflow(database, settings)
    review = reviews.request(session.token, UUID(version["id"]), "stage", str(uuid4()))
    assert review.model == "gpt-6.1-sol"
    sent = []

    def handle(request):
        sent.append(json.loads(request.content))
        return sse_response({
            "type": "response.completed", "response": responses_result(json.dumps({
                "summary": "明确了范围", "next_step": "自行核对空目录", "checks": [{
                    "index": 1, "verdict": "met", "evidence": "所有直接子项",
                    "feedback": "包括普通文件",
                }],
            })),
        })

    loop = AgentLoop(TutorWorkflow(database, settings), ChatCompletionsGateway(
        settings, httpx.MockTransport(handle),
    ))
    loop.run(review.run_id)
    wire, = sent
    assert wire["model"] == review.model and wire["reasoning"]["effort"] == "high"
    assert "JSON" in wire["input"][0]["content"]
    assert reviews.get(session.token, review.version_id, "stage").status == "accepted"


@pytest.mark.parametrize("vendor,address,protocol", [
    ("deepseek", "https://api.deepseek.com/v1/", "openai_responses"),
    ("openai", "https://api.openai.com/v1/", "openai_responses"),
    ("deepseek", "https://api.deepseek.com.relay.invalid/v1", "chat_completions"),
    ("openai", "https://relay.invalid/v1", "chat_completions"),
    ("dashscope", "https://relay.invalid/v1", "chat_completions"),
    ("custom", "https://api.anthropic.com/v1", "anthropic"),
])
def test_automatic_course_protocol_follows_the_destination(vendor, address, protocol):
    selected, _ = _language({"api_format": "auto", "base_url": address}, vendor)
    assert selected == protocol


def test_provider_and_model_selection_gate_new_requests_without_erasing_settings(saved_provider):
    from deeptutor.services.config.provider_runtime import resolve_llm_runtime_config

    from leornian.entrypoints.workspace_api import workspace_key

    client, catalog, settings = saved_provider
    client.headers["X-Leornian-Workspace"] = workspace_key(settings.workspace_home).decode()
    catalog.update(select_course_flash)
    for enabled, selected, ready in (
        (False, ["deepseek-flash"], False), (True, [], False), (True, ["deepseek-flash"], True),
    ):
        def configure(data, enabled=enabled, selected=selected):
            data["connections"][0].update(
                models_enabled=enabled,
                discovery={"status": "connected", "models": [{"id": "deepseek-flash"}],
                           "selected_model_ids": selected},
            )

        catalog.update(configure)
        saved = catalog.load()
        assert saved["services"]["llm"]["active_model_id"] == "flash"
        options = client.get("/api/settings/llm-options").json()
        assert bool(options["options"]) is ready
        assert bool(options["active"]) is ready
        assert client.get("/v1/tutor/availability").json()["ready"] is ready
        if ready:
            assert resolve_llm_runtime_config(catalog=saved).model == "deepseek-flash"
        else:
            with pytest.raises(ValueError, match="已停用"):
                resolve_llm_runtime_config(catalog=saved)


def test_service_choices_are_enforced_by_the_selected_channel(saved_provider):
    from deeptutor.services.config.provider_runtime import (
        resolve_llm_runtime_config,
        resolve_search_runtime_config,
        resolve_tts_runtime_config,
    )

    client, catalog, _ = saved_provider
    catalog.update(select_course_flash)
    data = catalog.load()
    source = data["connections"][0]
    source["model_services"] = {"deepseek-flash": ["tts"]}
    source["service_overrides"]["search"] = {"enabled": True, "binding": "tavily"}
    data["services"]["search"].update(active_profile_id="engine", profiles=[{
        "id": "engine", "provider": "tavily", "provider_ref": {"connection_id": source["id"]},
    }])
    data["services"]["tts"].update(active_profile_id="voice", active_model_id="speaker", profiles=[{
        "id": "voice", "binding": "custom", "provider_ref": {"connection_id": source["id"]},
        "models": [{"id": "speaker", "model": "deepseek-flash", "voice": "sample"}],
    }])
    data = catalog.save(data)
    assert not client.get("/v1/tutor/availability").json()["ready"]
    with pytest.raises(ValueError, match="已停用"):
        resolve_llm_runtime_config(catalog=data)
    assert resolve_tts_runtime_config(catalog=data).model == "deepseek-flash"
    assert resolve_search_runtime_config(catalog=data).provider == "tavily"
    data["connections"][0]["models_enabled"] = False
    assert resolve_search_runtime_config(catalog=data).provider == "none"
    with pytest.raises(ValueError, match="已停用"):
        resolve_tts_runtime_config(catalog=data)


def test_service_diagnostics_use_the_speech_sample_and_check_video_results(
    saved_provider, monkeypatch,
):
    from deeptutor.services import videogen, voice
    from deeptutor.services.config.test_runner import ConfigTestRunner, TestRun

    _, catalog, _ = saved_provider
    runner = ConfigTestRunner()
    received = []

    async def transcribe(audio, **options):
        assert audio.startswith(b"RIFF") and options["content_type"] == "audio/wav"
        assert any(audio[512:])
        received.append("audio")
        return "Welcome to the classroom."

    async def generate(prompt, **options):
        received.append("video")
        return b"sample", "video/mp4"

    monkeypatch.setattr(voice, "transcribe_audio", transcribe)
    monkeypatch.setattr(videogen, "generate_video", generate)
    for service, field, expected in (
        ("stt", "snippet", "Welcome to the classroom."), ("videogen", "bytes", 6),
    ):
        run = TestRun(id=service, service=service, persist_results=False)
        runner._run_sync(run, catalog.load())
        assert run.status == "completed"
        assert run.events[-2][field] == expected
        assert run.events[-1]["type"] == "completed"
    assert received == ["audio", "video"]


def test_auto_protocol_matches_workspace_chat_and_respects_manual_choices(saved_provider):
    from deeptutor.services.config.provider_runtime import resolve_llm_runtime_config

    client, catalog, _ = saved_provider
    catalog.update(select_course_flash)
    for fields, protocol, wire in (
        ({"api_format": "auto"}, "openai_responses", "responses"),
        ({"api_format": "openai_chat"}, "chat_completions", "chat_completions"),
        ({"wire_api": "chat_completions"}, "chat_completions", "chat_completions"),
        ({"api_format": "openai_responses", "base_url": "https://relay.invalid/v1"},
         "openai_responses", "responses"),
        ({"api_format": "auto", "base_url": "https://relay.invalid/v1"},
         "chat_completions", "chat_completions"),
        ({"provider": "openai", "base_url": ""}, "openai_responses", "responses"),
        ({"provider": "anthropic", "base_url": ""}, "anthropic", "auto"),
        ({"provider": "azure_openai", "base_url": "https://class.openai.azure.com"},
         "azure_openai", "auto"),
        ({"provider": "dashscope", "base_url": ""}, "dashscope", "auto"),
        ({"provider": "dashscope", "base_url": "", "api_format": "openai_chat"},
         "chat_completions", "chat_completions"),
        ({"provider": "custom", "base_url": "https://relay.invalid/v1/responses"},
         "openai_responses", "responses"),
        ({"provider": "custom", "base_url": "https://relay.invalid/v1/messages"},
         "anthropic", "auto"),
        ({"provider": "custom", "base_url": "https://relay.invalid/v1/responses",
          "service_overrides": {"llm": {"enabled": True, "base_url": "https://relay.invalid/v1"}}},
         "chat_completions", "chat_completions"),
    ):
        def select(current, fields=fields):
            connection = current["connections"][0]
            connection.update(provider="deepseek", base_url="https://api.deepseek.com")
            connection.pop("api_format", None)
            connection.pop("wire_api", None)
            connection.update(fields)

        catalog.update(select)
        saved = catalog.load()
        chat = resolve_llm_runtime_config(catalog=saved)
        assert chat.wire_api == wire, fields
        if protocol == "anthropic":
            assert chat.api_format == "anthropic"
        if protocol in {"dashscope", "azure_openai"}:
            assert chat.binding == protocol
        if fields.get("provider") == "custom":
            assert chat.effective_url == "https://relay.invalid/v1"
        assert client.get("/v1/tutor/availability").json()["protocol"] == protocol
        connection = client.post("/v1/workspace-models", headers={"Idempotency-Key": str(uuid4())},
                                 json={"provider_id": "connection:shared", "operation": "chat"})
        assert connection.status_code == 200 and connection.json()["protocol"] == protocol
        assert saved == catalog.load()


def test_relay_full_endpoint_and_auth_reach_workspace_and_course(saved_provider, database, session):
    from deeptutor.services.config.provider_runtime import resolve_llm_runtime_config
    from deeptutor.services.llm.factory import complete_with_config
    from deeptutor.services.llm.usage_ledger import usage_records
    from deeptutor.services.model_selection.runtime import llm_config_from_resolved

    from leornian.entrypoints.workspace_api import workspace_key
    from leornian.entrypoints.workspace_usage import _report

    client, catalog, settings = saved_provider
    received = []
    listings = []

    class Relay(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            listings.append((self.path, self.headers))
            data = json.dumps({"data": [
                {"id": "relay/upstream-2026",
                 "supports_reasoning_disable": True,
                 "supported_parameters": ["tools", "response_format", "reasoning"],
                 "architecture": {"input_modalities": ["text", "image"]},
                 "supported_reasoning_efforts": ["low", "high", "high", "bogus"]},
                {"id": "deepseek-flash", "effort": {"supported_levels": ["low", "high", "max"]}},
                {"id": "claude", "capabilities": {
                    "effort": {"supported": True, "high": {"supported": True},
                               "low": {"supported": False}, "xhigh": {"supported": True}},
                }},
                {"id": "basic", "supported_parameters": ["reasoning"]},
                {"id": "disabled", "capabilities": {"reasoning": False, "extra": "ignored"}},
                {"id": "required", "supported_reasoning_efforts": ["none", "high"],
                 "supports_reasoning_disable": False},
            ]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append((self.path, self.headers, payload["model"]))
            body = json.dumps({
                "id": "local", "object": "chat.completion", "model": payload["model"],
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"},
                             "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110,
                          "prompt_tokens_details": {"cached_tokens": 60}},
            }).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    def configure(current):
        select_course_flash(current)
        current["connections"][0].update(
            name="Local relay", provider="custom", api_format="openai_chat",
            base_url=address, endpoint_mode="full", auth_mode="custom",
            auth_header="X-Relay-Key", api_key="test-relay-credential",
            extra_headers={"X-Project": "test-relay-project"},
        )
        current["services"]["llm"]["profiles"][0]["models"][0].update(
            name="My teacher", model="relay/upstream-2026", reasoning_effort="",
            capabilities={"vision": False, "tools": False, "reasoning": False},
            course_token_rates={"currency": "CNY", "input": 2, "read": 1, "output": 5},
        )

    with ThreadingHTTPServer(("127.0.0.1", 0), Relay) as server:
        address = f"http://127.0.0.1:{server.server_port}/custom/invoke/"
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            catalog.update(configure)
            client.headers["X-Leornian-Workspace"] = workspace_key(settings.workspace_home).decode()
            saved = client.get("/api/settings/catalog").json()
            entry = saved["catalog"]["connections"][0]
            assert entry["api_key"] == "***"
            check = {
                **entry, "connection_id": entry["id"], "binding": "custom",
                "base_url": f"http://127.0.0.1:{server.server_port}/v1", "endpoint_mode": "base",
            }
            discovery = client.post("/api/settings/test-provider", json=check)
            assert discovery.json()["status"] == "connected"
            levels = {item["id"]: item.get("supported_reasoning_efforts")
                      for item in discovery.json()["models"]}
            assert levels == {
                "relay/upstream-2026": ["none", "low", "high"],
                "deepseek-flash": ["none", "low", "high", "max"],
                "claude": ["high", "xhigh"], "basic": None, "disabled": [], "required": ["high"],
            }
            flags = {item["id"]: item.get("capabilities") for item in discovery.json()["models"]}
            assert flags["disabled"] == {"reasoning": False}
            assert flags["relay/upstream-2026"] == dict.fromkeys(
                ("reasoning", "vision", "tools", "json_output"), True,
            )
            assert len(listings) == 1
            assert listings[0][0] == "/v1/models"
            assert listings[0][1]["X-Relay-Key"] == "test-relay-credential"
            assert "Authorization" not in listings[0][1]
            entry["discovery"] = discovery.json()
            response = client.put("/api/settings/catalog", json=saved)
            assert response.is_success
            model = response.json()["catalog"]["services"]["llm"]["profiles"][0]["models"][0]
            assert model["capabilities"] == flags["relay/upstream-2026"]
            options = client.get("/api/settings/llm-options").json()["options"]
            assert options[0]["supported_reasoning_efforts"] == ["none", "low", "high"]
            assert options[0]["supports_vision"] and options[0]["declared_reasoning"]
            with database.transaction() as db:
                models = UserModels(db, settings)
                selection = {"profile_id": "lang", "model_id": "flash", "reasoning_effort": "max"}
                assert models.course_model(session.actor, "tutor.v1", selection=selection) is None
                selection["reasoning_effort"] = "none"
                assert models.course_model(session.actor, "tutor.v1", selection=selection)
                selection["reasoning_effort"] = "high"
                assert models.course_model(session.actor, "tutor.v1", selection=selection)
            auto = client.post("/api/settings/test-provider", json={**check, "auth_mode": "auto"})
            assert auto.json()["models"] == discovery.json()["models"]
            entry["auth_header"] = "Host"
            assert client.put("/api/settings/catalog", json=saved).status_code == 422
            runtime = resolve_llm_runtime_config(catalog=catalog.load())
            config = llm_config_from_resolved(runtime)
            answer = asyncio.run(complete_with_config(config, "hello", max_retries=1))
            assert answer == "ok"
            year = datetime.now(UTC).year
            report = _report(usage_records(0, 10**10), [], year, ZoneInfo("UTC"))
            assert report["totals"]["total_calls"] == 1
            channel, = report["channels"]
            assert channel["workspace_provider_id"] == "connection:shared"
            assert channel["cache_hit_rate"] == 0.6
            assert channel["estimated_costs"] == {"CNY": 0.00019}
            with database.transaction() as db:
                models = UserModels(db, settings)
                binding = models.binding(session.actor, "tutor.v1")
                gateway = ChatCompletionsGateway(models.resolve_chat(session.actor, binding))
                assert gateway.endpoint == address
                request = gateway.request(
                    [{"role": "user", "content": "hello"}], require_tool=False, allowed_tools=(),
                )
                assert "test-relay-" not in repr((binding, request, gateway.settings))
                receipt = gateway.send(gateway.endpoint, request)
                assert receipt.http_status == 200 and receipt.response_streamed is False
                rejected = gateway._receipt(
                    "test-relay-credential", 400, "test-relay-project", None,
                )
                assert "test-relay-" not in repr(rejected)
                catalog.update(lambda c: c["connections"][0].update(auth_mode="bearer"))
                with pytest.raises(BusinessError, match="Frozen model configuration changed"):
                    models.resolve_chat(session.actor, binding)
        finally:
            server.shutdown()
            thread.join()
    assert len(received) == 2
    for path, headers, model in received:
        assert (path, model) == ("/custom/invoke/", "relay/upstream-2026")
        assert headers["X-Relay-Key"] == "test-relay-credential"
        assert headers["X-Project"] == "test-relay-project"
        assert not any(name in headers for name in ("Authorization", "api-key", "x-api-key"))


def test_course_stage_uses_assigned_channel_and_rechecks_it_before_send(
    saved_provider, database, session,
):
    _, catalog, settings = saved_provider

    def assign(current):
        select_course_flash(current)
        current["connections"].append({
            "id": "review", "name": "Reviewer", "provider": "custom",
            "base_url": "https://relay.invalid/v1", "api_key": "review-test-key",
            "api_format": "anthropic", "auth_mode": "bearer",
        })
        llm = current["services"]["llm"]
        llm["profiles"][0]["models"].append({
            "id": "other", "name": "Other", "model": "review-model",
            "provider_ref": {"connection_id": "review"},
        })
        llm["course_models"] = {
            role: {"profile_id": "lang", "model_id": "other"}
            for role in ("planner.v1", "item_blind.v1", "item_review.v1")
        }

    catalog.update(assign)
    with database.transaction() as db:
        models = UserModels(db, settings)
        task = models.course_model(session.actor, "planner.v1")
        assert task["workspace_provider_id"] == "connection:review"
        assert "review-test-key" not in repr(task)
        for role in ("tutor.v1", "delivery_review.v1", "item_author.v1"):
            stage = models.for_stage(task, role)
            assert models.resolve_chat(session.actor, stage).model_name == "deepseek-flash"
        blind = models.for_stage(task, "item_blind.v1")
        config = models.resolve_chat(session.actor, blind)
        assert config.model_name == "review-model"
        assert config.model_protocol == "anthropic"
        assert config.model_channel.auth_mode == "bearer"
        catalog.update(lambda c: c["services"]["llm"].pop("course_models"))
        with pytest.raises(BusinessError, match="Frozen model configuration changed"):
            models.resolve_chat(session.actor, blind)
        assert models.binding(session.actor, "item_blind.v1")["model"] == "deepseek-flash"


@pytest.mark.parametrize("planning", [True, False])
def test_course_composer_binds_model_and_effort_only_to_the_submitted_turn(
    database, session, saved_provider, setup_tutor, planning,
):
    client, catalog, settings = saved_provider
    conversation = setup_tutor[2]
    role = "planner.v1" if planning else "tutor.v1"

    def configure(current):
        select_course_flash(current)
        llm = current["services"]["llm"]
        llm["profiles"][0]["models"].append({
            "id": "other", "name": "Other", "model": "selected-language",
            "provider_ref": {"connection_id": "shared"},
        })
        llm["course_models"] = {
            stage: {"profile_id": "lang", "model_id": "flash"}
            for stage in (role, "delivery_review.v1")
        }

    catalog.update(configure)
    available = client.get("/v1/tutor/availability", params={"role": role}).json()
    assert (available["profile_id"], available["model_id"]) == ("lang", "flash")
    suffix = "plan-requests" if planning else "turns"
    url = f"/v1/conversations/{conversation.id}/{suffix}"
    key = {"Idempotency-Key": str(uuid4())}
    selection = {"profile_id": "lang", "model_id": "other", "reasoning_effort": "low"}
    data = {"text": "Explain the next step.", "llm_selection": selection}
    if planning:
        data.update(expected_revision=0, discussion=True)
    accepted = client.post(url, json=data, headers=key)
    assert accepted.status_code == 202, accepted.text
    assert client.post(url, json=data, headers=key).json() == accepted.json()
    with database.transaction() as db:
        models = UserModels(db, settings)
        task = Deliveries(db).for_run(accepted.json()["run_id"])["context_manifest"]["course_model"]
        speaker = models.for_stage(task, role)
        resolved = models.resolve_chat(session.actor, speaker)
        assert resolved.model_name == "selected-language"
        assert resolved.model_reasoning_effort == "low"
        reviewer = models.for_stage(task, "delivery_review.v1")
        assert models.resolve_chat(session.actor, reviewer).model_name == "deepseek-flash"
        assert models.binding(session.actor, role)["catalog_model_id"] == "flash"
        catalog.update(lambda current: current["connections"][0].update(api_key="offline-rotated"))
        with pytest.raises(BusinessError, match="Frozen model configuration changed"):
            models.resolve_chat(session.actor, speaker)
    selection["reasoning_effort"] = "high"
    assert client.post(url, json=data, headers=key).json()["code"] == "idempotency_conflict"


def test_workspace_inherits_provider_default_and_keeps_explicit_effort_and_local_prices(
    saved_provider, session, database,
):
    _, catalog, settings = saved_provider

    def configure(current):
        select_course_flash(current)
        model = current["services"]["llm"]["profiles"][0]["models"][0]
        model.pop("reasoning_effort")
        model["course_reasoning_efforts"] = {
            "item_blind.v1": "default", "item_author.v1": "adaptive",
        }
        model["course_token_rates"] = {
            "currency": "USD", "input": 2, "read": 0.5, "write": 4, "output": 8,
        }

    catalog.update(configure)
    manifest = {"item_prompt_layout": "item-prefix.v8", "item_kind": "choice"}
    with database.transaction() as db:
        models = UserModels(db, settings)
        binding = models.binding(session.actor, "item_review.v1")
        gateway = ChatCompletionsGateway(models.resolve_chat(session.actor, binding))
        role = RoleSpec(policy_version="item_review.v1", messages=[], context_manifest=manifest)
        policy = gateway.policy(role)
        assert binding["course_efforts"]["default"] == ""
        assert policy["provider_default_effort"]
        request = gateway.request([], require_tool=False, allowed_tools=(), policy=policy)
        assert "token_rates" not in request and "currency" not in str(request)
        assert "reasoning" not in chat_payload("openai_responses", request)
        author = models.resolve_chat(session.actor, {**binding, "role": "item_author.v1"})
        assert ChatCompletionsGateway(author).policy(role.model_copy(
            update={"policy_version": "item_author.v1"},
        ))["reasoning_effort"] == "low"
        blind = models.resolve_chat(session.actor, {**binding, "role": "item_blind.v1"})
        assert ChatCompletionsGateway(blind).policy(role.model_copy(
            update={"policy_version": "item_blind.v1"},
        ))["provider_default_effort"]
        catalog.update(lambda c: c["services"]["llm"]["profiles"][0]["models"][0].update(
            course_token_rates={"currency": "USD", "input": 12},
        ))
        assert models.resolve_chat(session.actor, binding).model_token_rates is None
    row = {
        "id": uuid4(), "run_id": uuid4(), "step": 1, "stage": "item_review.v1",
        "status": "result_recorded", "token_rates": policy["token_rates"],
        "usage": {"input_tokens": 20, "cache_read_input_tokens": 80,
                  "cache_creation_input_tokens": 10, "output_tokens": 5, "reasoning_tokens": 3},
    }
    cost = call_usage(row).estimated_cost
    assert cost.currency == "USD" and cost.amount == pytest.approx(160 / 1_000_000)
    assert call_usage({**row, "status": "unknown"}).estimated_cost is None
    assert call_usage({**row, "token_rates": None}).estimated_cost is None


def test_course_efforts_survive_catalog_edits_but_not_credential_rotation(
    saved_provider, session, database,
):
    _, catalog, settings = saved_provider
    actor = session.actor

    def configure(current, level):
        current["services"]["llm"]["profiles"][0]["models"][0].update(
            reasoning_effort=level, course_reasoning_efforts={},
        )

    catalog.update(select_course_flash)
    with database.transaction() as db:
        models = UserModels(db, settings)
        frozen = models.course_model(actor, "planner.v1")
        assert frozen["protocol"] == "openai_responses"
        catalog.update(lambda current: configure(current, "low"))
        for stage, expected in (
            ("planner.v1", "none"), ("tutor.v1", "high"), ("delivery_review.v1", "max"),
            ("item_author.v1", "none"), ("item_blind.v1", "low"), ("item_review.v1", "max"),
        ):
            role = RoleSpec(policy_version=stage, messages=[
                {"role": "system", "content": "Fixed"}, {"role": "user", "content": "Hello"},
            ], context_manifest={"planning_aligned_review": True, "route_discussion": 1})
            bodies = []
            for binding, effort in (({**frozen, "role": stage}, expected),
                                    (models.binding(actor, stage), "low")):
                gateway = ChatCompletionsGateway(models.resolve_chat(actor, binding))
                policy = gateway.policy(role)
                request = gateway.request(
                    role.messages, policy=policy, allowed_tools=(), require_tool=False,
                )
                body = chat_payload("openai_responses", request)
                assert body["reasoning"] == {"effort": effort}
                assert policy["thinking"] == ("disabled" if effort == "none" else "enabled")
                bodies.append((body["instructions"], body["input"]))
            assert bodies[0] == bodies[1]
        catalog.update(lambda current: configure(current, ""))
        gateway = ChatCompletionsGateway(models.resolve_chat(actor, models.binding(actor, stage)))
        assert "reasoning" not in chat_payload("openai_responses", gateway.request(
            role.messages, policy=gateway.policy(role), allowed_tools=(), require_tool=False,
        ))
        catalog.update(lambda current: current["connections"][0].update(api_key="offline-rotated"))
        with pytest.raises(BusinessError, match="Frozen model configuration changed"):
            models.resolve_chat(actor, frozen)


@pytest.mark.parametrize("configured_at_submit", [True, False])
def test_pack_keeps_efforts_across_stage_runs_and_automatic_revision(
    database, session, supply_setup, saved_provider, configured_at_submit, monkeypatch,
):
    monkeypatch.setattr("leornian.agent_runtime.gateway.resolve_destination", lambda *_: "1.1.1.1")
    _, catalog, settings = saved_provider
    _, _, reconciler_settings, plan, source = supply_setup
    supply = ItemSupply(database, settings)
    tutor = TutorWorkflow(database, settings)

    def assign_blind_solver(current):
        select_course_flash(current)
        llm = current["services"]["llm"]
        llm["profiles"][0]["models"].append({
            "id": "solver", "model": "blind-solver", "name": "Solver",
            "provider_ref": {"connection_id": "shared"}, "reasoning_effort": "low",
        })
        llm["course_models"] = {
            "item_blind.v1": {"profile_id": "lang", "model_id": "solver"},
        }

    if configured_at_submit:
        catalog.update(assign_blind_solver)
    accepted = supply.submit(session.token, plan.id, str(uuid4()), request_data(automatic=True))
    if not configured_at_submit:
        catalog.update(select_course_flash)

    efforts = []

    def clear_overrides(current):
        model = current["services"]["llm"]["profiles"][0]["models"][0]
        model["course_reasoning_efforts"] = {}

    def respond(request):
        body = json.loads(request.content)
        expected = "blind-solver" if configured_at_submit and role == "blind" else "deepseek-flash"
        assert body["model"] == expected
        assert request.headers["host"] == "api.deepseek.com"
        assert request.url.path == "/responses"
        efforts.append(body["reasoning"]["effort"])
        assert "course_efforts" not in str(body)
        context = json.loads(body["input"][-1]["content"][0]["text"])
        reply = authored_reply(value, context["author_task"]) if "author_task" in context else value
        return sse_response({
            "type": "response.completed", "response": responses_result(json.dumps(reply)),
        })

    loop = AgentLoop(tutor, ChatCompletionsGateway(settings, httpx.MockTransport(respond)))
    change_before = "author" if configured_at_submit else "blind"
    for role in ("author", "blind", *REVIEW_ROLES):
        if role == change_before:
            catalog.update(clear_overrides)
        pack = supply.get(session.token, accepted.pack_id)
        assert pack.pending_role == role
        if role == "author":
            value = document(source)
        elif role == "blind":
            value = blind()
        else:
            value = review(passed=role != "technical")
        loop.run(pack.pending_run_id)
    assert efforts == ["none", "low"] + ["max"] * len(REVIEW_ROLES)
    assert AutomaticSupply(database, reconciler_settings).advance(accepted.pack_id) == 1
    with database.transaction() as db:
        child = db.execute(
            "SELECT id FROM item_bank.packs WHERE predecessor_id=%s", (accepted.pack_id,),
        ).fetchone()
        next_model = UserModels(db, settings).binding(session.actor, "item_author.v1")
        assert next_model["course_efforts"] == {"default": "high"}
    successor = supply.get(session.token, child["id"])
    value = document(source)
    for item in value["items"]:
        item["prompt"] = "Revised decision: " + item["prompt"]
    loop.run(successor.pending_run_id)
    assert efforts[-1] == "none"
    assert supply.get(session.token, child["id"]).pending_role == "blind"


def test_material_cards_resolve_their_own_interfaces(saved_provider):
    client, catalog, _ = saved_provider
    url = "/v1/workspace-models"
    expected = {
        "ocr": ("chat_completions", "https://api.openai.com/v1"),
        "embedding": ("chat_completions", "https://api.openai.com/v1"),
        "rerank": ("cohere_v2", "https://rerank.example"),
    }
    for operation, (protocol, endpoint) in expected.items():
        result = client.post(url, headers={"Idempotency-Key": str(uuid4())}, json={
            "provider_id": "connection:shared", "operation": operation,
        })
        assert result.status_code == 200
        value = result.json()
        assert (value["protocol"], value["base_url"]) == (protocol, endpoint)
        assert value["workspace_operation"] == operation

    def disable(current):
        current["connections"][0]["service_overrides"]["ocr"]["enabled"] = False

    catalog.update(disable)
    connections = client.get("/v1/model-configuration").json()["connections"]
    assert {row["workspace_operation"]: row["credential_present"] for row in connections} == {
        "ocr": False, "embedding": True, "rerank": True,
    }


def test_course_uses_the_default_embedding_for_documents_and_queries(
    database, session, saved_provider,
):
    client, catalog, settings = saved_provider
    actor, document_op, query_op = session.actor, uuid4(), uuid4()
    endpoint = "http://127.0.0.1:9/custom-encode"

    def choose(current):
        current["connections"][0]["service_overrides"]["embedding"]["base_url"] = endpoint
        current["services"]["embedding"].update(
            active_profile_id="vectors", active_model_id="first",
            profiles=[{
                "id": "vectors", "name": "Vectors", "binding": "custom",
                "provider_ref": {"connection_id": "shared"},
                "models": [
                    {"id": "first", "model": "first-vector", "dimension": "4"},
                    {"id": "second", "model": "second-vector", "dimension": "8"},
                ],
            }],
        )

    catalog.update(choose)
    with database.transaction() as db:
        models = UserModels(db, settings)
        before = models.binding(actor, "embedding")
        assert before["catalog_model_id"] == "first"
        assert models.embedding_space(actor, before)["dimensions"] == 4
        for operation, text, kind in [
            (document_op, "教材段落", "document"), (query_op, "想找教材里的示例", "query"),
        ]:
            assert prepare_material_call(
                db, actor, operation, models, "embedding",
                binding=before, texts=[text], text_type=kind,
            ) == before
            call = Runs(db).operation(operation)
            assert "offline-key-original" not in repr(call.context_manifest)
            assert call.request["input"] == [text]
            assert "dimensions" not in call.request

    def respond(request):
        assert request.url == httpx.URL(endpoint)
        assert request.headers["Authorization"] == "Bearer offline-key-original"
        assert json.loads(request.content)["model"] == "first-vector"
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [1, 0, 0, 0]}]})

    for operation in (document_op, query_op):
        vectors, saved = consume_material_call(
            database, settings, operation, Identity.digest(session.token), lambda *_: None,
            httpx.MockTransport(respond),
        )
        assert vectors == [[1, 0, 0, 0]]
        assert saved.endpoint == endpoint

    config = client.get("/v1/model-configuration").json()
    assert config["connections"] == config["profiles"] == config["mappings"] == []
    catalog.update(
        lambda current: current["services"]["embedding"].update(active_model_id="second")
    )
    with database.transaction() as db:
        models = UserModels(db, settings)
        with pytest.raises(BusinessError, match="Frozen model configuration changed"):
            models.resolve_material(actor, before)
        after = models.binding(actor, "embedding")
        assert after["model"] == "second-vector"
        assert models.embedding_space(actor, after)["dimensions"] == 8

    catalog.update(lambda current: (
        current["connections"][0]["service_overrides"]["embedding"].update(enabled=False)
    ))
    with database.transaction() as db, pytest.raises(BusinessError, match="嵌入模型"):
        UserModels(db, settings).binding(actor, "embedding")


def test_dashscope_workspace_embedding_display_path_is_not_the_api_root():
    from leornian.platform.workspace_models import _dedicated_url

    root = "https://ws-example.cn-beijing.maas.aliyuncs.com"
    assert _dedicated_url("dashscope", root + "/api/v1/embeddings") == (root, "cn-beijing")


def test_course_index_and_hybrid_search_follow_the_workspace_default(
    database, session, rag, saved_provider,
):
    _, catalog, settings = saved_provider

    def choose(current):
        current["services"]["embedding"].update(
            active_profile_id="vectors", active_model_id="course-vector",
            profiles=[{
                "id": "vectors", "name": "DashScope vectors", "binding": "aliyun",
                "base_url": (
                    "https://dashscope.aliyuncs.com/api/v1/services/embeddings/"
                    "text-embedding/text-embedding"
                ),
                "api_key": "offline-catalog-key",
                "models": [
                    {"id": "course-vector", "model": "different-embedding", "dimension": "8"},
                ],
            }],
        )

    catalog.update(choose)
    settings = replace(settings, material_storage_dir=rag["settings"].material_storage_dir)
    rag["intake"].settings = settings
    prepare(rag, session)

    searches = MaterialSearchWorkflow(database, settings)
    search = searches.submit(
        session.token, str(uuid4()),
        MaterialSearchInput(
            demand_id=rag["demand"].id, expected_demand_revision=1, query="Iteration print items",
        ),
    )
    searches.execute(search.id, rag["transport"])
    ready = searches.get(session.token, search.id)
    assert ready.status == "ready", ready
    vectors = rag["sent"][:2]
    assert [call["model"] for call in vectors] == ["different-embedding", "different-embedding"]
    assert [call["parameters"]["text_type"] for call in vectors] == ["document", "query"]
    assert all(call["parameters"]["dimension"] == 8 for call in vectors)


def test_saved_material_receipt_survives_a_key_change(database, session, saved_provider):
    client, catalog, settings = saved_provider
    key = {"Idempotency-Key": str(uuid4())}
    response = client.post("/v1/workspace-models", headers=key, json={
        "provider_id": "connection:shared", "operation": "rerank", "allow_private_material": True,
        "profile": {"model": "rank-passage", "label": "Rerank", "operation": "rerank"},
    })
    assert response.status_code == 200
    profile = client.get("/v1/model-configuration").json()["profiles"][0]
    assert client.put("/v1/model-role-mappings/rerank", json={
        "profile_id": profile["id"], "expected_profile_revision": 1, "expected_mapping_revision": 0,
    }).status_code == 200

    actor, operation_id = session.actor, uuid4()
    with database.transaction() as db:
        prepare_material_call(
            db, actor, operation_id, UserModels(db, settings), "rerank",
            texts=["First passage", "Second passage"], query="Where are the examples?",
        )
        calls = Runs(db)
        call = calls.operation(operation_id)
        assert calls.dispatch(call.id)
        calls.record(call.id, Receipt(
            body='{"results":[{"index":0,"relevance_score":0.2},{"index":1,"relevance_score":0.9}]}',
            http_status=200,
        ))
    catalog.update(lambda current: current["connections"][0].update(api_key="offline-key-rotated"))
    ranks, saved = consume_material_call(
        database, settings, operation_id, Identity.digest(session.token), lambda *_: None,
    )
    assert ranks == [1, 0] and saved.id == call.id
