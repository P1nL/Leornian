"""Record numeric service measurements in the workspace's existing usage ledger."""

import logging
import time
from contextlib import contextmanager
from uuid import uuid4

from leornian.platform.service_pricing import service_snapshot

logger = logging.getLogger(__name__)


def catalog_snapshot(catalog, service, profile, model=None):
    from deeptutor.services.config.provider_links import provider_source

    ref = (model or {}).get("provider_ref") or profile.get("provider_ref")
    if not ref and profile.get("connection_id"):
        ref = {"connection_id": profile["connection_id"]}
    source = provider_source(catalog, ref)[0] if ref else profile
    origin = (ref or {}).get("service", service)
    if ref and ref.get("connection_id"):
        origin = "connection"
    identifier = f"{origin}:{source['id']}"
    return service_snapshot(source, identifier, service, str((model or {}).get("model") or ""))


@contextmanager
def service_call(snapshot, model, protocol, *, source=""):
    from deeptutor.services.llm import usage_ledger
    from deeptutor.services.llm.metrics import current_usage

    current = current_usage.get()
    started = time.time()
    call = {
        **snapshot, "provider": protocol, "workspace_protocol": protocol, "model": model,
        "estimated": False, "status": "interrupted", "call_id": uuid4().hex, "quantities": {},
    }
    try:
        yield call
        call["status"] = "completed"
    finally:
        # Course search can run in the worker, outside the API's transport installer.
        usage_ledger._CALL_FIELDS |= {
            "service", "service_rate", "quantities", "workspace_provider_id",
            "workspace_provider_name", "workspace_protocol",
        }
        try:
            usage_ledger.record_call(
                usage_ledger.ledger_path(), call, started_at=started,
                session_id=current.session_id if current else "",
                turn_id=current.turn_id if current else "",
                source=source or (current.source if current else ""),
            )
        except Exception:
            # A local accounting failure must not cause a provider request to be repeated.
            logger.exception("Could not record workspace service usage")


def search_snapshot(provider, key, address):
    """Match the actual search adapter, including non-default fallback engines."""
    from deeptutor.services.config.provider_links import resolve_profile_provider
    from deeptutor.services.config.provider_runtime import get_model_catalog_service

    catalog = get_model_catalog_service().load()
    candidates = []
    for profile in catalog.get("services", {}).get("search", {}).get("profiles", []):
        effective = resolve_profile_provider(catalog, "search", profile)
        if effective.get("provider") != provider:
            continue
        if (effective.get("api_key") or "") != (key or ""):
            continue
        if (effective.get("base_url") or "") != (address or ""):
            continue
        candidates.append(catalog_snapshot(catalog, "search", profile))
    return candidates[0] if len(candidates) == 1 else {"service": "search"}


@contextmanager
def search_usage(provider, key, address, *, source=""):
    try:
        snapshot = search_snapshot(provider, key, address)
    except Exception:
        logger.warning("Could not identify the search channel for usage accounting")
        snapshot = {"service": "search"}
    with service_call(snapshot, provider, provider, source=source):
        yield
