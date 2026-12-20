"""Attach channel prices at resolution and measure one call at the adapter boundary."""

import logging
import math
from contextvars import ContextVar
from functools import wraps
from inspect import signature
from io import BytesIO

from tinytag import TinyTag, TinyTagException

from leornian.agent_runtime.usage_view import receipt_tokens
from leornian.platform.workspace_service_usage import catalog_snapshot, search_usage, service_call

logger = logging.getLogger(__name__)
measuring = ContextVar("workspace_service_measurement", default=False)


class _ServiceHeaders(dict):
    """Keep snapshots on the resolved config, separate from the HTTP header entries."""

    def __init__(self, headers, snapshot):
        super().__init__(headers or {})
        self.snapshot = snapshot


def _resolver(kind, resolve):
    from deeptutor.services.config import provider_runtime

    @wraps(resolve)
    def wrapped(catalog=None, *, service=None):
        loaded = provider_runtime._load_catalog(catalog)
        manager = service or provider_runtime.get_model_catalog_service()
        config = resolve(loaded, service=manager)
        try:
            profile = manager.get_active_profile(loaded, kind)
            model = manager.get_active_model(loaded, kind)
            if profile and model and model.get("model") == config.model:
                snapshot = catalog_snapshot(loaded, kind, profile, model)
                config.extra_headers = _ServiceHeaders(config.extra_headers, snapshot)
        except Exception:
            logger.warning("Unable to attach the %s usage snapshot", kind)
        return config

    return wrapped


def _duration(data):
    try:
        seconds = TinyTag.get(file_obj=BytesIO(data), tags=False).duration
    except (TinyTagException, ValueError, OSError):
        return None
    return seconds if seconds and seconds > 0 and math.isfinite(seconds) else None


def _measure(call, payload, result):
    kind = call["service"]
    quantities = call["quantities"]
    if kind == "imagegen":
        quantities["images"] = len(result)
    elif kind == "embedding":
        if payload.texts and not payload.contents:
            quantities["characters"] = sum(map(len, payload.texts))
        tokens = receipt_tokens(result.usage)
        count = tokens.get("total", tokens.get("input"))
        if count is not None:
            call.update(total_tokens=count, prompt_tokens=count, completion_tokens=0)
    elif kind in {"stt", "tts", "videogen"}:
        if kind == "tts":
            quantities["characters"] = len(payload)
        if kind == "videogen" and isinstance(result, str):
            # Submission returns a task ID and gives no evidence of render duration.
            return
        seconds = _duration(payload if kind == "stt" else result[0])
        if seconds is not None:
            quantities["video_seconds" if kind == "videogen" else "audio_seconds"] = seconds


def _meter(method, embedding_config=None):
    payload_key = next(iter(signature(method).parameters))

    @wraps(method)
    async def measured(*args, **kwargs):
        config = embedding_config or (args[1] if len(args) > 1 else kwargs.get("config"))
        snapshot = getattr(getattr(config, "extra_headers", None), "snapshot", None)
        if not snapshot or measuring.get():
            return await method(*args, **kwargs)
        # Some STT adapters delegate transcribe_cues to transcribe. Video generation
        # delegates its submission to submit_task. Both represent one user call.
        token = measuring.set(True)
        try:
            with service_call(snapshot, config.model, config.provider_name) as call:
                result = await method(*args, **kwargs)
                try:
                    payload = args[0] if args else kwargs[payload_key]
                    _measure(call, payload, result)
                except Exception:
                    logger.warning("Unable to read %s measurements", snapshot["service"])
                return result
        finally:
            measuring.reset(token)

    return measured


def install_service_accounting():
    from deeptutor.services import config, search
    from deeptutor.services.config import provider_runtime, test_runner
    from deeptutor.services.embedding import config as embedding_config
    from deeptutor.services.embedding.client import EmbeddingClient
    from deeptutor.services.imagegen.adapters import IMAGEGEN_ADAPTERS
    from deeptutor.services.settings import provider_probe
    from deeptutor.services.videogen.adapters import VIDEOGEN_ADAPTERS
    from deeptutor.services.voice.adapters import STT_ADAPTERS, TTS_ADAPTERS

    for kind in ("embedding", "stt", "tts", "imagegen", "videogen"):
        name = f"resolve_{kind}_runtime_config"
        original = getattr(provider_runtime, name)
        resolve = _resolver(kind, original)
        for module in (provider_runtime, config, test_runner, embedding_config):
            if getattr(module, name, None) is original:
                setattr(module, name, resolve)

    for registry, methods in (
        (TTS_ADAPTERS, ("synthesize",)),
        (STT_ADAPTERS, ("transcribe", "transcribe_cues")),
        (IMAGEGEN_ADAPTERS, ("generate",)),
        (VIDEOGEN_ADAPTERS, ("generate", "submit_task")),
    ):
        for adapter in registry.values():
            for name in methods:
                setattr(adapter, name, _meter(getattr(adapter, name)))

    initialize = EmbeddingClient.__init__

    @wraps(initialize)
    def init_client(client, *args, **kwargs):
        initialize(client, *args, **kwargs)
        client.adapter.embed = _meter(client.adapter.embed, client.config)

    EmbeddingClient.__init__ = init_client
    run = search._run_provider
    test = provider_probe.test_search_access

    @wraps(run)
    def search_provider(provider_name, query, provider_kwargs):
        with search_usage(provider_name, provider_kwargs.get("api_key"),
                          provider_kwargs.get("base_url")):
            return run(provider_name, query, provider_kwargs)

    @wraps(test)
    def search_test(binding, base_url, api_key, **kwargs):
        with search_usage(binding, api_key, base_url, source="settings"):
            return test(binding, base_url, api_key, **kwargs)

    search._run_provider = search_provider
    provider_probe.test_search_access = search_test
