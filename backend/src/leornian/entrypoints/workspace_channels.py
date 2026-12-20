"""Apply saved channel settings at the native workspace's existing provider boundary."""

import asyncio
import json
from contextvars import ContextVar
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException

from leornian.platform.language_channel import LanguageChannel
from leornian.platform.model_discovery import (
    advertised_capabilities,
    advertised_efforts,
    automatic_capabilities,
    channel_efforts,
    channel_model_enabled,
)
from leornian.platform.model_network import pin_request, resolve_destination, validate_endpoint
from leornian.platform.workspace_models import _language, channel_rates
from leornian.shared_kernel.errors import BusinessError


class _ChannelHeaders(dict):
    """Carry routing options through the upstream config without adding wire headers."""

    def __init__(self, headers, channel, snapshot):
        super().__init__(headers)
        self.channel = channel
        self.snapshot = snapshot

    def __bool__(self):
        # An explicit channel takes precedence over the vendor-wide fallback headers.
        return True


def native_profile(profile, connection, ref, service_name, model):
    from deeptutor.services.config.provider_runtime import _to_headers

    source = connection or profile
    if not model or not source.get("id"):
        return profile
    override = (source.get("service_overrides") or {}).get("llm")
    if override is not None and not override.get("enabled"):
        raise ValueError("The selected provider has disabled its language service.")
    channel = None
    address = profile["base_url"]
    headers = _to_headers(profile.get("extra_headers"))
    if source.get("endpoint_mode") == "full" or source.get("auth_mode", "auto") != "auto":
        channel = LanguageChannel.from_profile(profile, source)
        address = channel.endpoint or address
        local = urlsplit(address).hostname in {"127.0.0.1", "::1", "localhost"}
        validate_endpoint(address, local)
    ref = ref or {}
    origin = "connection" if ref.get("connection_id") else ref.get("service", service_name)
    protocol, _ = _language(profile, profile["binding"], connection=connection)
    snapshot = {
        "workspace_provider_id": f"{origin}:{source['id']}",
        "workspace_provider_name": str(source.get("name") or profile["binding"])[:100],
        "workspace_protocol": protocol,
        "token_rates": channel_rates(model),
    }
    return {**profile, "base_url": address,
            "extra_headers": _ChannelHeaders(headers, channel, snapshot)}


def _install_channel_accounting():
    from deeptutor.services.llm import metrics, usage_ledger

    # The provider instance belongs to a resolved channel, even after a default switch.
    current = ContextVar("workspace_call_channel", default=None)
    measure = metrics.measure_provider_call
    record = usage_ledger.record_call
    usage_ledger._CALL_FIELDS |= {
        "workspace_provider_id", "workspace_provider_name", "workspace_protocol", "token_rates",
    }

    async def measure_call(call, **kwargs):
        provider = getattr(call, "__self__", None)
        token = current.set(getattr(provider, "workspace_channel", None))
        try:
            return await measure(call, **kwargs)
        finally:
            current.reset(token)

    def record_call(path, call, **kwargs):
        snapshot = current.get()
        if snapshot:
            call = {**call, **snapshot}
        return record(path, call, **kwargs)

    metrics.measure_provider_call = measure_call
    usage_ledger.record_call = record_call


def apply_channel_capabilities(catalog):
    """Resolve model features in the current catalog snapshot without writing on read."""
    from deeptutor.services.config.provider_links import provider_source

    languages = {}
    for service in ("llm", "task"):
        for profile in catalog.get("services", {}).get(service, {}).get("profiles") or []:
            if not isinstance(profile, dict):
                continue
            for index, model in enumerate(profile.get("models") or []):
                if not isinstance(model, dict):
                    continue
                ref = model.get("provider_ref") or profile.get("provider_ref")
                if not ref and profile.get("connection_id"):
                    ref = {"connection_id": profile["connection_id"]}
                try:
                    source = provider_source(catalog, ref)[0] if ref else profile
                except ValueError:
                    continue
                resolved = automatic_capabilities(source, profile, model)
                profile["models"][index] = resolved
                if service == "llm" and profile.get("id") and model.get("id"):
                    languages[profile["id"], model["id"]] = source, resolved
    return languages


def _install_model_discovery():
    from deeptutor.api.routers import settings
    from deeptutor.multi_user import model_access
    from deeptutor.services.settings import provider_probe

    # The upstream probe paginates once, then discards all fields except id and services.
    # Its capability pass still sees the original items from this request.
    listing = ContextVar("channel_model_metadata", default=None)
    detect = provider_probe.detect_capabilities
    classify = provider_probe.model_services
    probe = provider_probe.probe_provider
    options = settings.list_llm_options

    def model_services(item):
        declared = item.get("services")
        names = {"llm", "task", "ocr", "embedding", "rerank", "stt", "tts", "imagegen", "videogen"}
        if isinstance(declared, list):
            kinds = [kind for kind in declared if isinstance(kind, str) and kind in names]
            if kinds:
                return list(dict.fromkeys(kinds))
        kind = str(item.get("type") or "").lower()
        if kind in {"ocr", "rerank", "reranker", "reranking"}:
            return ["ocr" if kind == "ocr" else "rerank"]
        return classify(item)

    def detect_capabilities(items):
        metadata = listing.get()
        if metadata is not None:
            for item in items:
                if not isinstance(item, dict):
                    continue
                flags = advertised_capabilities(item)
                levels = advertised_efforts(item)
                features = {}
                if levels is not None:
                    features["supported_reasoning_efforts"] = levels
                if flags:
                    features["capabilities"] = flags
                if features:
                    for name in provider_probe.collect_model_names([item]):
                        metadata[name] = features
        return detect(items)

    async def discover(*args, **kwargs):
        metadata = {}
        token = listing.set(metadata)
        try:
            result = await probe(*args, **kwargs)
            for item in result["models"]:
                item.update(metadata.get(item["id"], {}))
            return result
        finally:
            listing.reset(token)

    def model_options(catalog):
        models = apply_channel_capabilities(catalog)
        result = options(catalog)
        visible = []
        for option in result["options"]:
            match = models.get((option["profile_id"], option["model_id"]))
            if not match:
                visible.append(option)
                continue
            source, model = match
            if not channel_model_enabled(source, model):
                continue
            levels = channel_efforts(source, model)
            if levels is not None:
                option["supported_reasoning_efforts"] = levels
            visible.append(option)
        result["options"] = visible
        active = result.get("active")
        if active and not any(
            row["profile_id"] == active["profile_id"] and row["model_id"] == active["model_id"]
            for row in visible
        ):
            result["active"] = None
        return result

    provider_probe.model_services = model_services
    provider_probe.detect_capabilities = detect_capabilities
    provider_probe.probe_provider = discover
    settings.list_llm_options = model_access.list_llm_options = model_options


def install_channel_transport():
    from deeptutor.services.config import provider_runtime
    from deeptutor.services.config.model_catalog import ModelCatalogService
    from deeptutor.services.config.provider_links import provider_source
    from deeptutor.services.llm import provider_factory

    from leornian.entrypoints.workspace_service_tests import install_service_samples

    install_service_samples()
    active_profile = ModelCatalogService.get_active_profile

    def selected_profile(self, catalog, service_name):
        profile = active_profile(self, catalog, service_name)
        if not profile or service_name != "search":
            return profile
        ref = profile.get("provider_ref")
        if not ref and profile.get("connection_id"):
            ref = {"connection_id": profile["connection_id"]}
        source = provider_source(catalog, ref)[0] if ref else profile
        if channel_model_enabled(source, {}, "search"):
            return profile
        return {"id": profile["id"], "provider": "none"}

    ModelCatalogService.get_active_profile = selected_profile
    normalize = provider_runtime._to_headers
    cache_key = provider_factory._provider_cache_key
    build = provider_factory._build_runtime_provider
    _install_channel_accounting()
    _install_model_discovery()

    def headers(value):
        return value if isinstance(value, _ChannelHeaders) else normalize(value)

    def key(config, loop):
        base = cache_key(config, loop)
        if isinstance(config.extra_headers, _ChannelHeaders):
            channel = config.extra_headers.channel
            snapshot = json.dumps(config.extra_headers.snapshot, sort_keys=True)
            route = (channel.endpoint, channel.auth_mode, channel.auth_header) if channel else ()
            return (*base, snapshot, *route)
        return base

    def build_provider(llm_config, **options):
        if not isinstance(llm_config.extra_headers, _ChannelHeaders):
            return build(llm_config, **options)
        channel = llm_config.extra_headers.channel
        snapshot = llm_config.extra_headers.snapshot
        if channel is None:
            config = llm_config.model_copy(update={"extra_headers": dict(llm_config.extra_headers)})
            provider = build(config, **options)
            provider.workspace_channel = snapshot
            return provider
        config = llm_config.model_copy(update={"extra_headers": {}})
        address = config.effective_url or config.base_url
        local = urlsplit(address).hostname in {"127.0.0.1", "::1", "localhost"}
        validate_endpoint(address, local)
        if not config.get_api_key() and not local:
            raise ValueError("A model channel needs a saved API key.")
        provider = build(config, configure_env=False, native_enabled=False)
        provider.workspace_channel = snapshot
        client = getattr(getattr(provider, "_client", None), "_client", None)
        if not isinstance(client, httpx.AsyncClient):
            raise ValueError("This provider cannot use a custom HTTP channel.")

        async def prepare(request):
            if channel.endpoint:
                if request.method != "POST":
                    raise ValueError("This channel defines a single inference endpoint.")
                request.url = httpx.URL(channel.endpoint)
            token = (
                request.headers.get("x-api-key") or request.headers.get("api-key")
                or request.headers.get("authorization", "").removeprefix("Bearer ")
                or config.get_api_key()
            )
            channel.apply(request.headers, token)
            destination = await asyncio.to_thread(resolve_destination, address, local)
            pin_request(request, address, destination)

        client.follow_redirects = False
        client.event_hooks["request"].append(prepare)
        return provider

    provider_runtime._to_headers = headers
    provider_factory._provider_cache_key = key
    provider_factory._build_runtime_provider = build_provider


def install_channel_routes(app, dependencies):
    from deeptutor.api.routers import settings
    from deeptutor.services.keypool import primary_api_key
    from deeptutor.services.settings.provider_probe import probe_provider

    class ChannelProbe(settings.ProviderProbePayload):
        endpoint_mode: str = "base"
        auth_mode: str = "auto"
        auth_header: str = ""

    @app.get("/api/settings/catalog", dependencies=dependencies, include_in_schema=False)
    async def get_channels():
        result = await settings.get_catalog()
        apply_channel_capabilities(result["catalog"])
        return result

    @app.put("/api/settings/catalog", dependencies=dependencies, include_in_schema=False)
    async def save_channels(payload: settings.CatalogPayload):
        settings._require_settings_admin()
        catalog = payload.catalog
        services = catalog.get("services", {})
        sources = [
            *(catalog.get("connections") or []),
            *(services.get("llm", {}).get("profiles") or []),
            *(services.get("task", {}).get("profiles") or []),
        ]
        for source in sources:
            if not isinstance(source, dict) or not ({"endpoint_mode", "auth_mode"} & source.keys()):
                continue
            try:
                LanguageChannel.from_profile(source)
            except (TypeError, ValueError, AttributeError, BusinessError):
                raise HTTPException(
                    422, "请检查渠道地址和认证头，附加请求头需为 JSON 对象且不能重复认证头。",
                ) from None
        apply_channel_capabilities(catalog)
        return await settings.update_catalog(payload)

    @app.post("/api/settings/test-provider", dependencies=dependencies, include_in_schema=False)
    async def discover(payload: ChannelProbe):
        if payload.service == "search" or (
            payload.auth_mode == "auto" and payload.endpoint_mode == "base"
        ):
            return await settings.test_provider_connection(payload)
        settings._require_settings_admin()
        current = settings.get_model_catalog_service().load()
        draft = settings.get_settings_draft_service().load().get("catalog")
        if isinstance(draft, dict):
            current = settings.restore_catalog_secrets(draft, current)
        fields = payload.model_dump()
        fields["id"] = payload.connection_id or payload.profile_id
        if payload.connection_id:
            proposed = {"connections": [fields]}
            resolved = settings.restore_catalog_secrets(proposed, current)["connections"][0]
        else:
            proposed = {"services": {payload.service: {"profiles": [fields]}}}
            restored = settings.restore_catalog_secrets(proposed, current)
            resolved = restored["services"][payload.service]["profiles"][0]
        secret = primary_api_key(resolved.get("api_key")) or ""
        try:
            channel = LanguageChannel.from_profile(resolved)
            local = urlsplit(payload.base_url).hostname in {"127.0.0.1", "::1", "localhost"}
            validate_endpoint(payload.base_url, local)
        except (TypeError, ValueError, BusinessError):
            raise HTTPException(400, "Invalid channel address or headers.") from None
        if (
            secret == settings.CATALOG_SECRET_MASK
            or (payload.api_key == settings.CATALOG_SECRET_MASK and not secret)
            or settings.CATALOG_SECRET_MASK in channel.extra_headers.values()
        ):
            raise HTTPException(400, "Enter the channel credentials again.")
        if channel.endpoint and not channel.endpoint.rstrip("/").endswith(
            ("/chat/completions", "/responses", "/messages")
        ):
            # A custom operation path does not imply a sibling model-list endpoint.
            return {"status": "unavailable", "models": []}
        headers = {}
        channel.apply(headers, secret)
        return await probe_provider(
            payload.binding, payload.base_url, secret if channel.auth_mode == "auto" else None,
            payload.api_format, headers, payload.api_version,
        )
