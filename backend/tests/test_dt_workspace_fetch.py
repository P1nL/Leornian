import asyncio
import json

import httpx
import pytest
from test_web_browser import workspace_home as workspace_home

from leornian.entrypoints.api import create_app
from leornian.platform.config import Settings
from leornian.platform.workspace_fetch import WorkspaceWebFetchTool

PAGE = "https://example.invalid/guide"


@pytest.fixture
def fetch_service(monkeypatch):
    from deeptutor.services.fetch.providers import deepseek
    from deeptutor.tools import web_fetch

    for key in ("DEEPSEEK_FETCH_API_KEY", "DEEPSEEK_API_KEY", "DEEPSEEK_FETCH_BASE_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(deepseek, "_catalog_deepseek_api_key", lambda: "")
    monkeypatch.setattr(web_fetch, "_is_disallowed_host", lambda host: host == "127.0.0.1")

    def unexpected_local(**_options):
        pytest.fail("Chat tried to open the origin directly")

    monkeypatch.setattr(web_fetch, "_default_client_factory", unexpected_local)
    requests = []
    response = {"status": 200}

    def fetch(request):
        requests.append((
            request.method, request.url.path, request.headers["authorization"],
            json.loads(request.content),
        ))
        body = json.dumps({"title": "Guide", "content": "# Guide"}).encode()
        return httpx.Response(response["status"], stream=httpx.ByteStream(body))

    def client(**options):
        return httpx.AsyncClient(transport=httpx.MockTransport(fetch), **options)

    monkeypatch.setattr(
        deepseek.DeepSeekFetchProvider, "_default_client_factory", staticmethod(client),
    )
    return requests, response


@pytest.mark.parametrize(("backend", "key", "error"), [
    ("local", "test-key", "No remote page reader is enabled"),
    ("deepseek", "", "Remote page retrieval is unavailable"),
])
def test_chat_fetch_has_no_local_or_implicit_paid_fallback(
    monkeypatch, fetch_service, backend, key, error,
):
    monkeypatch.setenv("DEEPTUTOR_FETCH_BACKEND", backend)
    monkeypatch.setenv("DEEPSEEK_FETCH_API_KEY", key)
    result = asyncio.run(WorkspaceWebFetchTool().execute(url=PAGE))
    assert not result.success
    assert error in result.content
    assert fetch_service[0] == []


@pytest.mark.parametrize("status", [200, 503])
def test_chat_fetch_uses_configured_remote_without_falling_back(
    monkeypatch, fetch_service, status,
):
    requests, response = fetch_service
    monkeypatch.setenv("DEEPTUTOR_FETCH_BACKEND", "deepseek")
    monkeypatch.setenv("DEEPSEEK_FETCH_API_KEY", "test-key")
    response["status"] = status

    result = asyncio.run(WorkspaceWebFetchTool().execute(url=PAGE, backend="local"))
    assert requests == [("POST", "/v1/tools/fetch", "Bearer test-key", {"url": PAGE})]
    if status == 200:
        assert result.success
        assert result.content == "# Guide"
        assert result.sources == [{"type": "web", "url": PAGE, "title": "Guide"}]
    else:
        assert not result.success
        assert "Remote page retrieval is unavailable" in result.content


def test_chat_fetch_keeps_private_urls_out_of_the_remote_call(monkeypatch, fetch_service):
    monkeypatch.setenv("DEEPTUTOR_FETCH_BACKEND", "deepseek")
    monkeypatch.setenv("DEEPSEEK_FETCH_API_KEY", "test-key")
    result = asyncio.run(WorkspaceWebFetchTool().execute(url="http://127.0.0.1/"))
    assert not result.success
    assert "Refusing" in result.content
    assert fetch_service[0] == []


def test_workspace_installs_remote_only_tool_in_current_and_reloaded_registries(
    monkeypatch, workspace_home,
):
    from deeptutor.api.routers import tools
    from deeptutor.runtime.registry import tool_registry
    from deeptutor.tools.builtin_specs import BUILTIN_TOOL_SPEC_BY_NAME, BUILTIN_TOOL_SPECS

    monkeypatch.setattr(tool_registry, "_default_registry", None)
    monkeypatch.setattr(tool_registry, "_default_plugin_scope", None)
    monkeypatch.setattr(tools, "BUILTIN_TOOL_TYPES", tools.BUILTIN_TOOL_TYPES)
    # Another app in this test process may already have replaced the mutable registry.
    fetch_spec = next(spec for spec in BUILTIN_TOOL_SPECS if spec.name == "web_fetch")
    monkeypatch.setitem(BUILTIN_TOOL_SPEC_BY_NAME, fetch_spec.name, fetch_spec)
    registry = tool_registry.get_tool_registry()
    assert not isinstance(registry.get("web_fetch"), WorkspaceWebFetchTool)

    create_app(Settings(workspace_home=str(workspace_home)))

    reloaded = tool_registry.ToolRegistry()
    reloaded.load_builtins()
    assert isinstance(registry.get("web_fetch"), WorkspaceWebFetchTool)
    assert isinstance(reloaded.get("web_fetch"), WorkspaceWebFetchTool)
    assert WorkspaceWebFetchTool in tools.BUILTIN_TOOL_TYPES
