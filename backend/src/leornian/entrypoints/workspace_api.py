"""Native workspace routes served by the Leornian application."""

import logging
import os
from contextlib import AsyncExitStack, asynccontextmanager
from functools import cache, partial
from pathlib import Path
from secrets import compare_digest, token_hex
from urllib.parse import urlsplit

from fastapi import Depends
from starlette.datastructures import Headers
from starlette.responses import JSONResponse

logger = logging.getLogger(__name__)


class WorkspaceIngress:
    """The local frontend signs native HTTP and WebSocket requests."""

    def __init__(self, app, *, key):
        self.app = app
        self.key = key

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if scope["type"] in {"http", "websocket"} and (
            path == "/ws" or path.startswith(("/api/", "/files/", "/ws/"))
        ):
            headers = Headers(scope=scope)
            host = headers.get("x-deeptutor-frontend-host")
            origin = headers.get("origin")
            callback = path == "/api/auth/openai-codex/callback" and scope.get("method") == "GET"
            try:
                local = not host or urlsplit(f"http://{host}").hostname in {
                    "localhost",
                    "127.0.0.1",
                    "::1",
                }
            except ValueError:
                local = False
            if (
                not compare_digest(headers.get("x-leornian-workspace", "").encode(), self.key)
                or not local
                or (origin and origin != f"http://{host}")
                or (headers.get("sec-fetch-site") == "cross-site" and not callback)
            ):
                if scope["type"] == "websocket":
                    return await send({"type": "websocket.close", "code": 1008})
                return await JSONResponse({"detail": "Local workspace access required."}, 403)(
                    scope,
                    receive,
                    send,
                )
        await self.app(scope, receive, send)


def workspace_key(home):
    root = Path(home)
    root.mkdir(parents=True, exist_ok=True)
    key = root / ".course-bridge-key"
    try:
        with open(key, "x", encoding="ascii", opener=_private_file) as handle:
            handle.write(token_hex(32))
    except FileExistsError:
        pass
    value = key.read_text(encoding="ascii").strip()
    if len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
        raise RuntimeError("Invalid workspace key")
    return value.encode("ascii")


def _private_file(path, flags):
    return os.open(path, flags, 0o600)


def speech_input_availability():
    from deeptutor.services.config.provider_runtime import resolve_stt_runtime_config

    try:
        config = resolve_stt_runtime_config()
    except ValueError:
        return {"configured": False}
    return {"configured": bool(config.model)}


def note_generation_availability(profile_id: str = "", model_id: str = ""):
    from deeptutor.modules.catalog import contribution_enabled
    from deeptutor.multi_user.context import get_current_user
    from deeptutor.multi_user.model_access import allowed_llm_options, apply_allowed_llm_selection
    from deeptutor.multi_user.tool_access import allowed_optional_tools
    from deeptutor.services.config.provider_runtime import resolve_imagegen_runtime_config
    from deeptutor.services.llm.exceptions import LLMConfigError
    from deeptutor.services.model_selection.runtime import resolve_llm_config_for_selection
    from deeptutor.services.settings.interface_settings import get_enabled_optional_tools

    selection = {"profile_id": profile_id, "model_id": model_id} if profile_id or model_id else None
    admin = get_current_user().is_admin
    chat = False
    try:
        if not admin:
            selection = apply_allowed_llm_selection(selection or allowed_llm_options()["active"])
        if admin or selection:
            config = resolve_llm_config_for_selection(selection)
            chat = bool(config.model and (config.effective_url or config.provider_mode == "oauth"))
    except (LLMConfigError, PermissionError, ValueError):
        pass

    allowed = allowed_optional_tools()
    imagegen = "tool_disabled"
    if (
        contribution_enabled("tools", "imagegen")
        and (allowed is None or "imagegen" in allowed)
        and "imagegen" in get_enabled_optional_tools()
    ):
        imagegen = "model_missing"
        try:
            if resolve_imagegen_runtime_config().api_key:
                imagegen = "ready"
        except ValueError:
            pass
    return {"chat": chat, "imagegen": imagegen}


UNAVAILABLE_WORKSPACE_ROUTES = (
    "/api/system/update",
    "/api/multi-user/guardians",
    "/api/multi-user/me/guardianships",
    "/api/multi-user/learners/{learner_user_id}/guardian-report",
    "/api/multi-user/learners/{learner_user_id}/materials",
    "/api/multi-user/learners/{learner_user_id}/restrictions",
    "/api/multi-user/learners/{learner_user_id}/credentials/reset",
)


@cache
def install_language_defaults():
    """Resolve auto at runtime so a catalog save retains the user's automatic choice."""
    from deeptutor.services.config import provider_runtime
    from deeptutor.services.config.provider_links import provider_source
    from deeptutor.services.keypool import primary_api_key
    from deeptutor.services.provider_registry import canonical_provider_name, find_gateway

    from leornian.entrypoints.workspace_channels import (
        apply_channel_capabilities,
        install_channel_transport,
        native_profile,
    )
    from leornian.entrypoints.workspace_service_usage import install_service_accounting
    from leornian.entrypoints.workspace_suggestions import install_workspace_suggestions
    from leornian.platform.model_discovery import channel_model_enabled
    from leornian.platform.workspace_models import language_profile

    install_channel_transport()
    install_service_accounting()
    install_workspace_suggestions()
    active = provider_runtime._active_profile_and_model

    def active_profile(catalog, service, service_name):
        if service_name in {"llm", "task"}:
            apply_channel_capabilities(catalog)
        profile, model = active(catalog, service, service_name)
        if not profile:
            return profile, model
        ref = (model or {}).get("provider_ref") or profile.get("provider_ref")
        if not ref and profile.get("connection_id"):
            ref = {"connection_id": profile["connection_id"]}
        connection = None
        if ref:
            connection, _ = provider_source(catalog, ref)
        if model and not channel_model_enabled(connection or profile, model, service_name):
            raise ValueError("此模型或提供方已停用，请在「模型与服务」中重新选择。")
        if service_name not in {"llm", "task"}:
            return profile, model
        vendor = canonical_provider_name(profile.get("binding"))
        if not vendor:
            return profile, model
        if not ref and not profile.get("base_url"):
            # Older unlinked profiles can inherit a gateway URL from the provider pool.
            if vendor == "openai" and find_gateway(api_key=primary_api_key(profile.get("api_key"))):
                return profile, model
            mapped = provider_runtime._collect_provider_pool(catalog).get(vendor)
            if mapped and mapped.api_base:
                profile = {**profile, "base_url": mapped.api_base}
        resolved = language_profile(profile, vendor, connection=connection)
        return native_profile(resolved, connection, ref, service_name, model), model

    provider_runtime._active_profile_and_model = active_profile


def install_workspace(app, settings, database, bearer, tutor):
    from deeptutor.agents.chat.agentic_pipeline import AgenticChatPipeline
    from deeptutor.agents.loop.prompt_blocks import LoopPromptAssembler
    from deeptutor.api.router_loader import RouterLoader
    from deeptutor.api.routers import tools
    from deeptutor.api.routers.auth import require_admin, require_auth, require_learning_surface
    from deeptutor.core.errors import AccessError
    from deeptutor.modules.catalog import ModuleUnavailable, contribution_enabled, manifests
    from deeptutor.modules.catalog import module_enabled as enabled
    from deeptutor.runtime.registry.tool_registry import get_tool_registry
    from deeptutor.services.config import ensure_runtime_settings_files
    from deeptutor.services.path_service import get_path_service
    from deeptutor.services.setup import init_user_directories
    from deeptutor.services.workspace.activity import WorkspaceActivityMiddleware
    from deeptutor.tools.builtin_specs import (
        BUILTIN_TOOL_SPEC_BY_NAME,
        BUILTIN_TOOL_SPECS,
        BuiltinToolSpec,
    )

    from leornian.entrypoints.workspace_channels import install_channel_routes
    from leornian.entrypoints.workspace_dialogue import install_dialogue
    from leornian.entrypoints.workspace_exec import install_workspace_execution
    from leornian.entrypoints.workspace_media import install_media
    from leornian.entrypoints.workspace_usage import install_usage, learning_usage
    from leornian.modules.tutor.message_blocks import DEMO_INSTRUCTION, STUDY_INSTRUCTION

    expected = Path(settings.workspace_home).resolve()
    if not get_path_service().workspace_root.is_relative_to(expected):
        raise RuntimeError("Native workspace state does not match the Leornian deployment.")
    install_language_defaults()
    ensure_runtime_settings_files()
    init_user_directories()

    class ProductChatPrompt(LoopPromptAssembler):
        def __init__(self, *, prompts, language):
            general = prompts.get("general")
            if isinstance(general, str):
                prompts = {
                    **prompts,
                    "general": general.replace("DeepTutor", "Leornian")
                    + DEMO_INSTRUCTION + STUDY_INSTRUCTION,
                }
            super().__init__(prompts=prompts, language=language)

    AgenticChatPipeline.prompt_assembler_class = ProductChatPrompt
    app.add_middleware(WorkspaceActivityMiddleware)
    app.add_middleware(WorkspaceIngress, key=workspace_key(settings.workspace_home))

    @app.exception_handler(AccessError)
    async def access_error(_request, error):
        return JSONResponse({"detail": error.detail}, error.status_code)

    @app.exception_handler(ModuleUnavailable)
    async def module_error(_request, error):
        return JSONResponse({"detail": str(error)}, 409)

    fetch_spec = BuiltinToolSpec(
        "web_fetch", "leornian.platform.workspace_fetch:WorkspaceWebFetchTool",
    )
    BUILTIN_TOOL_SPEC_BY_NAME[fetch_spec.name] = fetch_spec
    get_tool_registry().register(fetch_spec.create())
    install_workspace_execution(database, settings)
    install_dialogue(database, settings)

    class InstalledTools:
        def __iter__(self):
            return (
                BUILTIN_TOOL_SPEC_BY_NAME[spec.name].load_class()
                for spec in BUILTIN_TOOL_SPECS
                if contribution_enabled("tools", spec.name)
            )

    tools.BUILTIN_TOOL_TYPES = InstalledTools()
    catalog = manifests()
    unavailable = UNAVAILABLE_WORKSPACE_ROUTES + tuple(
        path
        for name, module in catalog.items()
        if not enabled(name)
        for path in module.get("http_paths", ())
    )
    policies = {
        "public": [],
        "authenticated": [Depends(require_auth)],
        "learning": [Depends(require_learning_surface)],
        "admin": [Depends(require_admin)],
    }
    install_channel_routes(app, policies["admin"])
    unavailable += ("/api/settings/catalog", "/api/settings/test-provider")
    if enabled("co-writer"):
        app.add_api_route(
            "/api/documents/generation-availability",
            note_generation_availability,
            methods=["GET"],
            dependencies=policies["learning"],
            include_in_schema=False,
        )
    note_usage = learning_usage("co_writer")
    reading_usage = learning_usage("immersive_reading")
    if enabled("reading"):
        from leornian.entrypoints import workspace_reading

        app.add_api_route(
            "/api/voice/stt-availability",
            speech_input_availability,
            methods=["GET"],
            dependencies=policies["learning"],
            include_in_schema=False,
        )
        app.add_api_route(
            "/api/dashboard/learning-library/reading",
            workspace_reading.topic_library,
            methods=["GET"],
            dependencies=policies["learning"],
            include_in_schema=False,
        )
        app.include_router(
            workspace_reading.router,
            prefix="/api/reading",
            dependencies=[*policies["learning"], reading_usage],
            include_in_schema=False,
        )
    loader = RouterLoader(app)
    for route in sorted(
        (route for name, module in catalog.items() if enabled(name) for route in module["routes"]),
        key=lambda row: row["order"],
    ):
        if route["reference"].startswith("deeptutor.api.routers.video_learning:"):
            continue
        dependencies = policies[route["auth"]]
        if route["reference"] == "deeptutor.api.routers.dashboard:router":
            from leornian.entrypoints.workspace_suggestions import install_starter_routes

            unavailable += install_starter_routes(app, database, settings, dependencies)
        if route["reference"] == "deeptutor.api.routers.co_writer:router":
            dependencies = [*dependencies, note_usage]
        elif route["options"].get("prefix") == "/api/reading":
            dependencies = [
                *dependencies, reading_usage, Depends(workspace_reading.protect_document)
            ]
        loader.include(
            route["reference"],
            **route["options"],
            include_in_schema=False,
            exclude_paths=unavailable,
            dependencies=dependencies,
        )
    loader.include(
        "deeptutor.api.routers.modules:router",
        prefix="/api/modules",
        include_in_schema=False,
        dependencies=[Depends(require_auth)],
    )
    install_media(app, database, bearer, tutor)
    install_usage(app, settings, database, bearer)


@asynccontextmanager
async def workspace_lifespan(app, database, settings):
    from deeptutor.app.container import close_application_container, get_application_container
    from deeptutor.events.event_bus import get_event_bus
    from deeptutor.modules.catalog import module_enabled
    from deeptutor.modules.services import module_service_callbacks
    from deeptutor.runtime.background_leader import BackgroundLeaderSupervisor

    from leornian.entrypoints.workspace_dialogue import reconcile_dialogues
    from leornian.entrypoints.workspace_resume import release_waits, restore_waits

    container = get_application_container()

    async def recover():
        await restore_waits(container, database, settings)
        await container.recover_once()
        await reconcile_dialogues(database)

    app.state.application_container = container
    async with AsyncExitStack() as resources:
        await container.start()
        resources.push_async_callback(close_application_container)
        if module_enabled("knowledge"):
            from deeptutor.api.utils.progress_broadcaster import ProgressBroadcaster
            from deeptutor.api.utils.task_log_stream import get_task_stream_manager
            from deeptutor.knowledge.progress_events import install_progress_ports

            install_progress_ports(
                broadcast=ProgressBroadcaster.get_instance().broadcast,
                emit_task_event=get_task_stream_manager().emit,
            )
            resources.callback(
                partial(install_progress_ports, broadcast=None, emit_task_event=None),
            )
        await container.run_startup_data_migrations()
        if module_enabled("memory"):
            from deeptutor.services.memory import (
                migrate_partner_surface_if_needed,
                migrate_v1_if_needed,
            )
            from deeptutor.services.path_service import get_path_service

            get_path_service().migrate_legacy_memory_markdown()
            migrate_v1_if_needed()
            migrate_partner_surface_if_needed()
        event_bus = get_event_bus()
        await event_bus.start()
        resources.push_async_callback(event_bus.stop)
        supervisor = BackgroundLeaderSupervisor(
            container.coordinator,
            container.worker_id,
            start_callbacks=module_service_callbacks("start", container),
            stop_callbacks=module_service_callbacks("stop", container),
            recovery_callback=recover,
            renew_interval_seconds=container.settings.renew_interval_seconds,
            recovery_interval_seconds=container.settings.recovery_interval_seconds,
        )
        # A returning browser may answer a saved card as soon as the app accepts sockets.
        await restore_waits(container, database, settings)
        await supervisor.start()
        resources.push_async_callback(supervisor.close)
        resources.push_async_callback(release_waits, container, database, settings)
        logger.info("Native workspace routes are ready")
        yield
