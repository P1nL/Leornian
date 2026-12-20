"""Resolve course model credentials from the local owner's saved provider."""

import hmac
import json
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

from pydantic import ValidationError

from leornian.platform.language_channel import LanguageChannel
from leornian.platform.model_contracts import (
    CHAT_ROLES,
    MODEL_PROTOCOLS,
    CourseTokenRates,
    ModelConnectionInput,
    ModelProfileParameters,
)
from leornian.platform.model_discovery import (
    automatic_capabilities,
    channel_efforts,
    channel_model_enabled,
    unavailable_channel_models,
)
from leornian.platform.model_network import validate_endpoint
from leornian.platform.model_presets import PRESETS, matches_preset_protocol
from leornian.platform.service_pricing import service_snapshot
from leornian.platform.workspace_search import WorkspaceSearch
from leornian.shared_kernel.errors import BusinessError
from leornian.vendor.deeptutor.embedding_wire import cohere_endpoint


@dataclass(frozen=True)
class WorkspaceModelConnection:
    configuration: ModelConnectionInput
    revision: str
    channel: LanguageChannel
    unavailable_models: frozenset[str] = frozenset()


@dataclass(frozen=True)
class WorkspaceChatModel:
    connection: ModelConnectionInput
    parameters: ModelProfileParameters
    profile_id: str
    model_id: str
    provider_id: str
    revision: str
    capacity_source: str
    reasoning_effort: str
    course_efforts: dict[str, str]
    token_rates: dict | None
    channel: LanguageChannel


@dataclass(frozen=True)
class WorkspaceEmbeddingModel:
    connection: ModelConnectionInput
    parameters: ModelProfileParameters
    profile_id: str
    model_id: str
    provider_id: str
    revision: str
    endpoint_url: str
    send_dimensions: bool | None


def _catalog(settings, actor):
    owner = WorkspaceSearch.for_actor(settings, actor)
    if owner is None:
        raise BusinessError("not_found", "本机工作区未关联此学习身份。")
    from deeptutor.multi_user.paths import get_admin_path_service

    home = owner.home.resolve()
    path = get_admin_path_service().get_settings_file("model_catalog").resolve()
    if not path.is_relative_to(home):
        raise _unavailable()
    try:
        catalog = json.loads(path.read_text(encoding="utf-8"))
        key = (home / ".course-bridge-key").read_bytes().strip()
    except (OSError, ValueError):
        raise _unavailable() from None
    if len(key) != 64 or not isinstance(catalog, dict):
        raise _unavailable()
    return catalog, key


def _unavailable():
    return BusinessError("model_unavailable", "请在「提供方」保存可用的模型服务和凭据。")


def _source(catalog, provider_id):
    from deeptutor.services.config.provider_links import provider_source

    kind, _, identity = provider_id.partition(":")
    if not identity or kind not in {
        "connection", "llm", "task", "embedding", "search", "tts", "stt", "imagegen", "videogen",
    }:
        raise _unavailable()
    ref = (
        {"connection_id": identity}
        if kind == "connection"
        else {"service": kind, "profile_id": identity}
    )
    try:
        source, origin = provider_source(catalog, ref)
    except ValueError:
        raise _unavailable() from None
    if kind != "connection" and source.get("connection_id") and any(
        row.get("id") == source["connection_id"] for row in catalog.get("connections", [])
    ):
        raise _unavailable()
    return source, origin


_OFFICIAL_FORMATS = {
    "https://api.deepseek.com": ("openai_responses", "https://api.deepseek.com"),
    "https://api.openai.com": ("openai_responses", "https://api.openai.com/v1"),
    "https://api.anthropic.com": ("anthropic", "https://api.anthropic.com/v1"),
}


def _dashscope_region(host):
    if host.endswith(".maas.aliyuncs.com"):
        return host.split(".")[-4]
    return {
        "dashscope.aliyuncs.com": "cn-beijing",
        "dashscope-intl.aliyuncs.com": "ap-southeast-1",
        "dashscope-us.aliyuncs.com": "us-east-1",
    }.get(host, "custom")


def language_profile(source, vendor, *, connection=None):
    """Resolve a copy after connection, model and service overrides have been combined."""
    from deeptutor.services.provider_registry import (
        api_format_for_provider,
        api_format_from_legacy,
        find_by_name,
        wire_api_from_api_format,
    )

    spec = find_by_name("dashscope" if vendor in {"aliyun", "qwen"} else vendor)
    binding = spec.name if spec else vendor
    fmt = api_format_for_provider(source.get("api_format"), spec)
    if fmt == "auto" and (not spec or spec.supports_wire_api_selection):
        fmt = api_format_from_legacy(spec, source.get("wire_api"))
    base = str(source.get("base_url") or "").strip().rstrip("/")
    if not base and spec:
        base = spec.default_api_base_for(fmt)
    if not spec or spec.api_formats:
        # The catalog strips the operation path when sharing a connection across services.
        # Retain its protocol hint only when the resolved destination is the same.
        connection = connection or {}
        override = (connection.get("service_overrides") or {}).get("llm") or {}
        declared = str(override.get("base_url") or connection.get("base_url") or "").strip()
        for suffix, endpoint_format in (
            ("/chat/completions", "openai_chat"),
            ("/responses", "openai_responses"),
            ("/messages", "anthropic"),
        ):
            if spec and endpoint_format not in spec.api_formats:
                continue
            if base.endswith(suffix) or declared.rstrip("/") == base + suffix:
                base = base.removesuffix(suffix)
                if fmt == "auto":
                    fmt = endpoint_format
                break
        official = _OFFICIAL_FORMATS.get(base.removesuffix("/v1").lower())
        if fmt == "auto" and official and (not spec or official[0] in spec.api_formats):
            fmt, base = official
        elif base.lower() == "https://api.openai.com":
            base += "/v1"
    parts = urlsplit(base)
    if binding == "dashscope" and _dashscope_region(parts.hostname or "") != "custom":
        if not parts.path:
            base += "/compatible-mode/v1"
    elif fmt == "auto" and base and binding in {"custom", "openai", "deepseek", "dashscope"}:
        # A relay's model name alone cannot establish support for Responses.
        fmt = "openai_chat"
    return {
        **source, "binding": binding, "base_url": base, "api_format": fmt,
        "wire_api": wire_api_from_api_format(fmt),
    }


def _language(source, vendor, *, connection=None):
    effective = language_profile(source, vendor, connection=connection)
    fmt = effective["api_format"]
    protocol = {
        "openai_responses": "openai_responses",
        "anthropic": "anthropic",
    }.get(fmt, "chat_completions")
    if effective["binding"] == "azure_openai":
        protocol = "azure_openai"
    elif effective["binding"] == "dashscope" and fmt == "auto":
        protocol = "dashscope"
    return protocol, effective["base_url"]


def _dedicated_url(protocol, address):
    parts = urlsplit(address)
    path = parts.path.rstrip("/")
    region = "custom"
    if protocol == "dashscope":
        region = _dashscope_region(parts.hostname or "")
        path = path.split("/api/v1/services/embeddings/", 1)[0]
        if path in {
            "", "/api/v1", "/api/v1/embeddings", "/compatible-mode/v1",
            "/compatible-mode/v1/chat/completions",
        }:
            path = ""
    elif protocol == "cohere_v2":
        for suffix in ("/v2/rerank", "/v2/embed", "/v2"):
            if path.endswith(suffix):
                path = path.removesuffix(suffix)
                break
    elif protocol == "ollama_embedding":
        for suffix in ("/api/embed", "/api/embeddings", "/api", "/v1"):
            if path.endswith(suffix):
                path = path.removesuffix(suffix)
                break
    elif protocol == "gemini_embedding":
        path = path.split("/models/")[0].removesuffix("/openai")
    else:
        for suffix in ("/chat/completions", "/embeddings", "/responses", "/messages"):
            if path.endswith(suffix):
                path = path.removesuffix(suffix)
                break
    return urlunsplit(parts._replace(path=path)), region


def _configuration(protocol, address, key, label, *, allow_keyless_local=False):
    endpoint, region = _dedicated_url(protocol, address)
    local = urlsplit(endpoint).hostname in {"localhost", "127.0.0.1", "::1"}
    if local and allow_keyless_local and not key:
        key = "sk-no-key-required"
    cfg = ModelConnectionInput(
        label=label[:100], protocol=protocol, base_url=endpoint, region=region,
        local_endpoint=local, enabled=True, api_key=key or None,
    )
    validate_endpoint(cfg.base_url, cfg.local_endpoint)
    return cfg


def _chat_parameters(model, cfg):
    from deeptutor.services.llm.context_window import (
        coerce_positive_int,
        resolve_effective_context_window,
    )

    name = model["model"]
    preset = next((
        profile for entry in PRESETS.values()
        if cfg.base_url.removesuffix("/v1") == entry["base_url"]
        and matches_preset_protocol(entry, cfg.protocol)
        for profile in entry["profiles"]
        if profile["operation"] == "chat" and profile["model"] == name
    ), {})
    context = None
    if model.get("context_window_source") != "default":
        context = (
            coerce_positive_int(model.get("context_window"))
            or coerce_positive_int(model.get("context_window_tokens"))
        )
    window = context or preset.get("context_tokens") or resolve_effective_context_window(
        model=name,
    )
    declared_output = coerce_positive_int(model.get("max_output_tokens"))
    maximum = declared_output or preset.get("max_output_tokens") or 4096
    output = min(maximum, window // 2, 2_000_000)
    effort = str(model.get("reasoning_effort") or "")
    reasoning = (model.get("capabilities") or {}).get("reasoning")
    # A listed reasoning capability allows selection, it does not choose an effort.
    default_thinking = preset.get("thinking") == "enabled" and reasoning is not False
    thinking = effort != "none" if effort else default_thinking
    parameters = ModelProfileParameters(
        label=str(model.get("name") or name)[:100], model=name, operation="chat",
        context_tokens=window, max_output_tokens=output,
        thinking="enabled" if thinking else "disabled",
        timeout_seconds=coerce_positive_int(model.get("request_timeout"))
        or preset.get("timeout_seconds", 300),
    )
    return parameters, effort, (
        "workspace-model-catalog" if context and declared_output
        else "workspace-provider-preset" if preset
        else "workspace-planning-budget"
    )


def _selected_model(catalog, service, unavailable, selection=None):
    bucket = catalog.get("services", {}).get(service, {})
    if selection is None:
        profile_id, model_id = bucket.get("active_profile_id"), bucket.get("active_model_id")
    elif isinstance(selection, dict):
        profile_id, model_id = selection.get("profile_id"), selection.get("model_id")
    else:
        raise unavailable
    profile = next((
        item for item in bucket.get("profiles", [])
        if item.get("id") == profile_id and not item.get("provider_only")
    ), None)
    model = next((
        item for item in (profile or {}).get("models", [])
        if item.get("id") == model_id and item.get("model")
    ), None)
    if not profile or not model:
        raise unavailable
    ref = model.get("provider_ref") or profile.get("provider_ref")
    if not ref and profile.get("connection_id"):
        ref = {"connection_id": profile["connection_id"]}
    if ref and ref.get("connection_id"):
        provider_id = f"connection:{ref['connection_id']}"
    elif ref:
        provider_id = f"{ref.get('service')}:{ref.get('profile_id')}"
    else:
        provider_id = f"{service}:{profile['id']}"
    return {**profile, "provider_ref": ref}, model, provider_id


def workspace_chat_model(settings, actor, *, role=None, selection=None, frozen_efforts=None):
    catalog, bridge_key = _catalog(settings, actor)
    if role is not None:
        assignments = _assignments(catalog)
        if role in assignments:
            selection = assignments[role]
    return _chat_model(catalog, bridge_key, selection, frozen_efforts)


def workspace_auxiliary_model(settings, actor):
    """Match the auxiliary group in Settings, independent of course and reading overrides."""
    catalog, bridge_key = _catalog(settings, actor)
    task = catalog.get("services", {}).get("task", {})
    if not isinstance(task, dict):
        raise _unavailable()
    mode = task.get("mode")
    if not mode:
        legacy = all(task.get(key) for key in ("profiles", "active_profile_id", "active_model_id"))
        mode = "profiles" if legacy else "inherit"
    service, selection = "llm", None
    if mode == "reference":
        selection = task.get("selection")
        if not isinstance(selection, dict):
            raise _unavailable()
    elif mode == "profiles":
        service = "task"
    elif mode != "inherit":
        raise _unavailable()
    return mode, _chat_model(catalog, bridge_key, selection, service=service, auxiliary=True)


def _assignments(catalog):
    assignments = catalog.get("services", {}).get("llm", {}).get("course_models", {})
    if not isinstance(assignments, dict) or any(
        not isinstance(value, dict) or not value.get("profile_id") or not value.get("model_id")
        for key, value in assignments.items() if key in CHAT_ROLES
    ):
        raise _unavailable()
    return {key: value for key, value in assignments.items() if key in CHAT_ROLES}


def channel_rates(model):
    try:
        rates = CourseTokenRates.model_validate(model.get("course_token_rates"))
    except ValidationError:
        # Partially entered prices must never block a call or imply a zero price.
        return None
    return rates.model_dump(exclude_none=True)


def course_chat_models(settings, actor, role, *, selection=None):
    """Resolve a task's default and exceptions from a single catalog revision."""
    catalog, bridge_key = _catalog(settings, actor)
    assignments = _assignments(catalog)
    if selection is not None:
        # The composer selects this conversation's speaker. Keep independent stage assignments.
        assignments.pop(role, None)
        primary = _chat_model(catalog, bridge_key, selection, speaker=role)
    else:
        primary = _chat_model(catalog, bridge_key, assignments.get(role))
    if not assignments:
        return primary, {}
    channels = {}
    for key, assigned in {"default": None, **assignments}.items():
        try:
            channels[key] = (
                primary if assigned == assignments.get(role)
                else _chat_model(catalog, bridge_key, assigned)
            )
        except BusinessError:
            # An unavailable secondary role blocks only the stage that needs it.
            channels[key] = None
    return primary, channels


def _chat_model(
    catalog, bridge_key, selection, frozen_efforts=None, *, speaker=None,
    service="llm", auxiliary=False,
):
    from deeptutor.services.config.provider_links import resolve_profile_provider
    from deeptutor.services.keypool import primary_api_key

    unavailable = BusinessError(
        "model_unavailable",
        "语言模型不可用。请在「模型与服务」核对提供方、默认模型和学习分配。",
    )
    profile, model, provider_id = _selected_model(catalog, service, unavailable, selection)
    try:
        source, _ = _source(catalog, provider_id)
        if not channel_model_enabled(source, model):
            raise unavailable
        model = automatic_capabilities(source, profile, model)
        effective = resolve_profile_provider(catalog, service, profile, model)
        channel = LanguageChannel.from_profile(effective, source)
        vendor = effective.get("binding") or source.get("provider") or "custom"
        protocol, address = _language(effective, vendor, connection=source)
        cfg = _configuration(
            protocol, channel.endpoint or address,
            primary_api_key(effective.get("api_key")), str(effective.get("name") or vendor),
            allow_keyless_local=True,
        )
        if frozen_efforts is None:
            overrides = {} if auxiliary else model.get("course_reasoning_efforts") or {}
            if not isinstance(overrides, dict):
                raise unavailable
            course_roles = (
                "planner.v1", "tutor.v1", "delivery_review.v1",
                "item_author.v1", "item_blind.v1", "item_review.v1",
            )
            efforts = {"default": model.get("reasoning_effort") or "", **{
                role: overrides[role] for role in course_roles if overrides.get(role)
            }}
            if speaker and (effort := selection.get("reasoning_effort")):
                levels = channel_efforts(source, model)
                if levels is not None and effort not in levels:
                    raise unavailable
                efforts[speaker] = effort
        else:
            efforts = frozen_efforts
        if (not isinstance(efforts, dict) or "default" not in efforts
                or any(not isinstance(value, str) for value in efforts.values())):
            raise unavailable
        if (cfg.protocol == "openai_responses" and urlsplit(cfg.base_url).hostname
                == "api.deepseek.com" and any(
                    value not in {"", "default", "adaptive", "none", "low", "high", "max"}
                    for value in efforts.values()
                )):
            raise BusinessError("model_unavailable", "请重新选择 DeepSeek 支持的思考等级。")
        parameters, effort, capacity_source = _chat_parameters(
            {**model, "reasoning_effort": efforts["default"]}, cfg,
        )
    except (BusinessError, ValidationError, ValueError, TypeError, AttributeError):
        raise unavailable from None
    revision = hmac.digest(
        bridge_key,
        json.dumps([
            profile["id"], model["id"], provider_id, cfg.protocol, cfg.base_url, cfg.region,
            cfg.secret(), parameters.model_dump(mode="json"), effort, capacity_source,
            *([efforts] if len(efforts) > 1 else []),
            *channel.revision_fields(),
        ], sort_keys=True).encode(),
        "sha256",
    ).hex()
    return WorkspaceChatModel(
        cfg, parameters, profile["id"], model["id"], provider_id, revision, capacity_source, effort,
        efforts, channel_rates(model), channel,
    )


def _embedding_adapter(binding):
    from deeptutor.services.config.embedding_endpoint import canonical_embedding_provider_name

    binding = {"dashscope": "aliyun", "qwen": "aliyun"}.get(binding, binding)
    adapter = canonical_embedding_provider_name(binding)
    return adapter, {
        "aliyun": "dashscope",
        "azure": "azure_openai",
        "azure_openai": "azure_openai",
        "cohere": "cohere_v2",
        "gemini": "gemini_embedding",
        "jina": "jina_embedding",
        "nvidia_nim": "nvidia_embedding",
        "ollama": "ollama_embedding",
    }.get(adapter, "chat_completions")


def workspace_embedding_model(settings, actor):
    from deeptutor.services.config.embedding_endpoint import (
        normalize_embedding_endpoint_for_display,
    )
    from deeptutor.services.config.provider_links import resolve_profile_provider
    from deeptutor.services.embedding.request_options import should_send_embedding_dimensions

    unavailable = BusinessError(
        "model_unavailable", "请在「嵌入模型」配置可用的默认模型及向量维度。",
    )
    try:
        catalog, bridge_key = _catalog(settings, actor)
        profile, model, provider_id = _selected_model(catalog, "embedding", unavailable)
        source, _ = _source(catalog, provider_id)
        if not channel_model_enabled(source, model, "embedding"):
            raise unavailable
        effective = resolve_profile_provider(catalog, "embedding", profile, model)
        adapter, protocol = _embedding_adapter(effective.get("binding") or "custom")
        address = normalize_embedding_endpoint_for_display(
            adapter, effective.get("base_url"), model["model"],
        )
        if protocol == "gemini_embedding" and address.endswith("/embeddings"):
            protocol = "chat_completions"
        cfg = _configuration(
            protocol, address, str(effective.get("api_key") or "").strip(),
            str(source.get("name") or adapter), allow_keyless_local=True,
        )
        parameters = ModelProfileParameters(
            label=str(model.get("name") or model["model"])[:100], model=model["model"],
            operation="embedding", embedding_dimensions=model.get("dimension"), timeout_seconds=60,
        )
        endpoint_url = ""
        if protocol in {"chat_completions", "jina_embedding", "nvidia_embedding", "cohere_v2"}:
            conventional = cfg.base_url + "/embeddings"
            if protocol == "cohere_v2":
                conventional = cohere_endpoint(cfg.base_url, "embed")
            elif protocol in {"jina_embedding", "nvidia_embedding"} and not urlsplit(
                cfg.base_url
            ).path:
                conventional = cfg.base_url + "/v1/embeddings"
            if address.rstrip("/") != conventional:
                endpoint_url = address.rstrip("/")
        send_dimensions = model.get("send_dimensions")
        if not isinstance(send_dimensions, bool):
            send_dimensions = None
        if protocol in {"chat_completions", "azure_openai"}:
            send_dimensions = should_send_embedding_dimensions(
                binding=adapter, model=parameters.model, dimension=parameters.embedding_dimensions,
                send_dimensions=send_dimensions,
            )
    except (BusinessError, ValidationError, ValueError):
        raise unavailable from None
    revision = hmac.digest(
        bridge_key,
        json.dumps([
            profile["id"], model["id"], provider_id, cfg.protocol, cfg.base_url, cfg.region,
            cfg.secret(), parameters.model_dump(mode="json"), endpoint_url, send_dimensions,
        ], sort_keys=True).encode(),
        "sha256",
    ).hex()
    return WorkspaceEmbeddingModel(
        cfg, parameters, profile["id"], model["id"], provider_id, revision,
        endpoint_url, send_dimensions,
    )


def workspace_material_usage(settings, actor, provider_id, operation, model):
    catalog, _ = _catalog(settings, actor)
    source, _ = _source(catalog, provider_id)
    return service_snapshot(source, provider_id, operation, model)


def workspace_model_connection(settings, actor, provider_id, operation):
    from deeptutor.services.keypool import primary_api_key

    catalog, bridge_key = _catalog(settings, actor)
    source, origin = _source(catalog, provider_id)
    service = "llm" if operation == "chat" else operation
    overrides = source.get("service_overrides") or {}
    override = overrides.get(service)
    if source.get("models_enabled") is False or (override and not override.get("enabled")) or (
        operation in {"ocr", "rerank"} and not (override or {}).get("enabled")
    ):
        raise _unavailable()
    override = override or {}
    vendor = source.get("provider") or source.get("binding") or "custom"
    binding = override.get("binding") or vendor
    base = str(source.get("base_url") or "").strip()
    address = override.get("base_url") or base
    if operation == "chat" or operation == "ocr" and not override.get("binding"):
        protocol, address = _language({**source, "base_url": address}, binding)
    elif operation == "ocr":
        protocol = binding
        if not address:
            _, address = _language({}, "dashscope" if binding == "dashscope" else vendor)
    elif operation == "embedding":
        from deeptutor.services.config.provider_runtime import EMBEDDING_PROVIDERS

        binding, protocol = _embedding_adapter(binding)
        spec = EMBEDDING_PROVIDERS.get(binding)
        default = spec.default_api_base if spec else ""
        if protocol == "gemini_embedding":
            default = "https://generativelanguage.googleapis.com/v1beta"
        elif protocol == "dashscope":
            default = "https://dashscope.aliyuncs.com"
        _, language_default = _language({}, vendor)
        if (origin in {"llm", "task", None} and default
                and base.rstrip("/") == language_default.rstrip("/")):
            base = ""
        address = override.get("base_url") or base or default
    elif operation == "rerank":
        protocol = {
            "aliyun": "dashscope", "qwen": "dashscope", "dashscope": "dashscope",
            "cohere": "cohere_v2", "cohere_v2": "cohere_v2",
        }.get(binding)
        address = address or (
            "https://dashscope.aliyuncs.com" if protocol == "dashscope" else "https://api.cohere.com"
        )
    else:
        raise _unavailable()
    if protocol not in MODEL_PROTOCOLS or operation not in MODEL_PROTOCOLS[protocol].operations:
        raise _unavailable()
    key = primary_api_key(source.get("api_key")) or ""
    try:
        channel = LanguageChannel.from_profile(source) if operation == "chat" else LanguageChannel()
        cfg = _configuration(
            protocol, channel.endpoint or address, key, str(source.get("name") or vendor),
        )
    except (ValidationError, ValueError, TypeError):
        raise _unavailable() from None
    # Freeze the effective destination and credential for prepared requests without storing the key.
    revision = hmac.digest(
        bridge_key,
        json.dumps([
            provider_id, operation, cfg.protocol, cfg.base_url, cfg.region, key,
            *channel.revision_fields(),
        ], sort_keys=True).encode(),
        "sha256",
    ).hex()
    return WorkspaceModelConnection(
        cfg, revision, channel, unavailable_channel_models(source, service),
    )
