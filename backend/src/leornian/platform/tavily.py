import json

import httpx

from leornian.agent_runtime.call_diagnostics import observe_exchange
from leornian.agent_runtime.contracts import Receipt
from leornian.platform.model_network import (
    PinnedModelTransport,
    redact_credential,
    resolve_destination,
)

TAVILY_ORIGIN = "https://api.tavily.com"


class TavilyGateway:
    def __init__(self, secret, *, transport=None):
        self.secret, self.transport = secret, transport

    def send(self, endpoint, request):
        if endpoint not in {TAVILY_ORIGIN + "/search", TAVILY_ORIGIN + "/extract"}:
            raise ValueError("Unsupported Tavily endpoint")
        transport = self.transport or PinnedModelTransport(
            TAVILY_ORIGIN, resolve_destination(TAVILY_ORIGIN, False),
        )
        with observe_exchange("tavily", timeout=75, connect_timeout=10, streaming=False,
                              http_errors=(httpx.HTTPError,)) as trace:
            with httpx.Client(
                transport=transport, timeout=httpx.Timeout(75, connect=10),
                follow_redirects=False, trust_env=False,
            ) as client, client.stream(
                "POST", endpoint, json=request, headers={"Authorization": f"Bearer {self.secret}"},
                extensions={"trace": trace.trace},
            ) as response:
                trace.headers(response.status_code)
                raw = bytearray()
                for chunk in response.iter_bytes():
                    trace.received(chunk)
                    raw.extend(chunk)
                trace.phase = "validate_response"
                body = redact_credential(raw.decode(response.encoding or "utf-8", errors="replace"),
                                         self.secret)
                try:
                    request_id = json.loads(raw).get("request_id")
                except (ValueError, AttributeError):
                    request_id = None
                return Receipt(
                    http_status=response.status_code, body=body,
                    provider_request_id=str(request_id) if request_id else None,
                )

    @staticmethod
    def result(body):
        value = json.loads(body)
        if not isinstance(value, dict) or not isinstance(value.get("results"), list):
            raise ValueError("Invalid Tavily result")
        return value
