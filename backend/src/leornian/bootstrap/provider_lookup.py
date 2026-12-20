import json

import httpx

from leornian.agent_runtime.usage_view import CallReceipts, known_completion
from leornian.modules.identity.application import Identity
from leornian.modules.identity.infrastructure import PgIdentityStore
from leornian.platform.config import Settings
from leornian.platform.model_network import PinnedModelTransport, resolve_destination
from leornian.platform.models import UserModels
from leornian.shared_kernel.errors import BusinessError


def lookup_stored(config, operation, transport=None):
    origin = "https://api.openai.com/v1"
    if config.model_base_url.rstrip("/") != origin:
        raise BusinessError("precondition_failed", "原连接不支持查询已存操作。")
    try:
        with httpx.Client(
            transport=transport or PinnedModelTransport(origin, resolve_destination(origin, False)),
            timeout=10,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            with client.stream(
                "GET",
                f"{origin}/chat/completions/{operation}",
                headers={"Authorization": "Bearer " + config.model_api_key},
            ) as r:
                if r.status_code == 404:
                    return "not_found_at_provider"
                if not r.is_success:
                    return "unconfirmed"
                raw = bytearray()
                for part in r.iter_bytes():
                    raw.extend(part)
                    if len(raw) > 4_000_000:
                        return "unconfirmed"
                body = json.loads(raw)
                return (
                    "found"
                    if isinstance(body, dict) and body.get("id") == operation
                    else "unconfirmed"
                )
    except (httpx.HTTPError, ValueError):
        return "unconfirmed"


def provider_lookup(database, token, call_id):
    with database.transaction() as db:
        actor = Identity(PgIdentityStore(db)).authenticate(token)
        rows = CallReceipts(db).rows(actor, call_id=call_id)
        if not rows:
            raise BusinessError("not_found", "找不到这次调用。")
        op = known_completion(rows[0])
        if not op:
            raise BusinessError("precondition_failed", "缺少可查询的原操作编号。")
        config = UserModels(db, Settings()).resolve_chat(actor, rows[0]["binding"])
    return {"call_id": call_id, "observation": lookup_stored(config, op)}
