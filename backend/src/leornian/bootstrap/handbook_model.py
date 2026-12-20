"""Resolve the route handbook's user-owned auxiliary channel at admission and dispatch."""

import hmac
import json
from dataclasses import fields

from leornian.agent_runtime.gateway import ChatCompletionsGateway
from leornian.bootstrap.model_configuration import configuration_scope
from leornian.platform.models import UserModels
from leornian.shared_kernel.errors import BusinessError

PURPOSE = "tutor-handbook.v1"


def _development_binding(settings, actor):
    ChatCompletionsGateway(settings).require_ready()
    # Bind the explicit development channel without persisting its headers or credentials.
    parameters = {
        field.name: getattr(settings, field.name) for field in fields(settings)
        if field.name.startswith("model_") and field.name not in {"model_channel", "model_api_key"}
    }
    parameters["channel"] = settings.model_channel.revision_fields()
    revision = hmac.digest(
        settings.model_api_key.encode(), json.dumps(parameters, sort_keys=True).encode(), "sha256",
    ).hex()
    return {
        "scope": "legacy_development", "owner_id": str(actor.id), "role": "tutor.v1",
        "model": settings.model_name, "protocol": settings.model_protocol, "operation": "chat",
        "development_revision": revision,
    }


def handbook_binding(connection, settings, actor) -> dict:
    if configuration_scope(settings) == "legacy_development":
        selected = _development_binding(settings, actor)
    else:
        selected = UserModels(connection, settings).auxiliary_binding(actor)
    return {**selected, "purpose": PURPOSE}


def handbook_gateway(
    connection, settings, actor, binding, transport=None,
) -> ChatCompletionsGateway:
    scope = configuration_scope(settings)
    if (
        not isinstance(binding, dict) or binding.get("purpose") != PURPOSE
        or binding.get("scope") != scope or binding.get("owner_id") != str(actor.id)
    ):
        raise BusinessError("model_unavailable", "Invalid handbook model binding.")
    selected = {key: value for key, value in binding.items() if key != "purpose"}
    if scope == "legacy_development":
        if selected != _development_binding(settings, actor):
            raise BusinessError("model_unavailable", "Development model changed before dispatch.")
        resolved = settings
    else:
        resolved = UserModels(connection, settings).resolve_auxiliary(actor, selected)
    gateway = ChatCompletionsGateway(resolved, transport=transport)
    gateway.model_binding = binding
    return gateway
