import asyncio
import base64
import json
import math
from pathlib import Path

import httpx

from leornian.agent_runtime.call_diagnostics import observe_exchange
from leornian.agent_runtime.contracts import Receipt
from leornian.agent_runtime.gateway import DeliveryUnknown, ModelProtocolError
from leornian.platform.model_network import (
    AsyncPinnedModelTransport,
    redact_credential,
    resolve_destination,
)
from leornian.vendor.deeptutor.embedding_wire import (
    cohere_endpoint,
    embedding_endpoint,
    embedding_payload,
    embedding_vectors,
    gemini_model_id,
)
from leornian.vendor.deeptutor.model_wire import (
    NATIVE_CHAT,
    chat_endpoint,
    chat_payload,
    native_chat_receipt,
    provider_headers,
)

PROBE_TEXTS = ["Leornian is a learning application.", "A fixed unrelated connection probe."]


class MaterialProbeGateway:
    """Dedicated, harmless connection probes; no chat policy, tools, or learner material."""

    def __init__(self, configuration, transport=None):
        self.configuration, self.transport = configuration, transport
        self.destination = None

    @property
    def endpoint(self):
        config = self.configuration
        if config.operation == "rerank":
            if config.protocol == "cohere_v2":
                return cohere_endpoint(config.base_url, "rerank")
            return config.base_url + "/api/v1/services/rerank/text-rerank/text-rerank"
        if config.operation == "embedding":
            return embedding_endpoint(config)
        base = config.base_url
        if config.protocol == "dashscope":
            base += "/compatible-mode/v1"
        return chat_endpoint(config.protocol, base)

    def probe(self):
        config = self.configuration
        policy = {
            "protocol": "material-" + config.operation + "-probe.v1",
            "timeout_seconds": config.timeout,
            "connect_timeout_seconds": 10,
            "response_bytes": 1_000_000,
        }
        if config.operation == "embedding":
            request = embedding_payload(config, PROBE_TEXTS, "document")
        elif config.operation == "rerank":
            request = {
                "model": config.model,
                "input": {"query": "Which document describes learning?", "documents": PROBE_TEXTS},
                "parameters": {"top_n": 2},
            }
            if config.protocol == "cohere_v2":
                request = {"model": config.model, **request["input"], "top_n": 2}
        else:
            image = (Path(__file__).parent / "assets" / "ocr-connection-probe.png").read_bytes()
            encoded = base64.b64encode(image).decode("ascii")
            request = {
                "model": config.model,
                "stream": False,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image_url",
                                "image_url": {"url": "data:image/png;base64," + encoded},
                            },
                            {"type": "text", "text": "Output only the text in the image."},
                        ],
                    }
                ],
            }
        return request, policy

    def check_destination(self, endpoint, request):
        config = self.configuration
        if config.protocol == "gemini_embedding":
            model = "models/" + gemini_model_id(config.model)
            matching_model = bool(request.get("requests")) and all(
                entry.get("model") == model for entry in request["requests"]
            )
        else:
            matching_model = request.get("model") == config.model
        if endpoint != self.endpoint or not matching_model:
            raise ModelProtocolError("provider_configuration_changed")
        if self.destination is None:
            self.destination = resolve_destination(
                config.base_url,
                config.local_endpoint,
            )
        if config.operation == "ocr" and config.protocol in NATIVE_CHAT:
            try:
                return chat_payload(config.protocol, {"max_tokens": 4096, **request})
            except (ValueError, KeyError, TypeError, AttributeError):
                raise ModelProtocolError("incompatible_provider_request") from None
        return request

    def send(self, endpoint, request, *, policy):
        wire = self.check_destination(endpoint, request)
        return asyncio.run(self._send(endpoint, wire, policy))

    async def _send(self, endpoint, request, policy):
        config = self.configuration
        transport = AsyncPinnedModelTransport(config.base_url, self.destination, self.transport)
        with observe_exchange(config.operation, timeout=policy["timeout_seconds"],
                              connect_timeout=policy["connect_timeout_seconds"],
                              streaming=False) as trace:
            async with (
                asyncio.timeout(policy["timeout_seconds"]),
                httpx.AsyncClient(
                    transport=transport,
                    trust_env=False,
                    follow_redirects=False,
                    timeout=httpx.Timeout(
                        policy["timeout_seconds"],
                        connect=policy["connect_timeout_seconds"],
                    ),
                ) as client,
                client.stream(
                    "POST",
                    endpoint,
                    json=request,
                    headers=provider_headers(config.protocol, endpoint, config.api_key),
                    extensions={"trace": trace.async_trace},
                ) as response,
            ):
                trace.headers(response.status_code)
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    trace.received(chunk)
                    body.extend(chunk)
                    if len(body) > policy["response_bytes"]:
                        raise DeliveryUnknown("response_too_large")
                trace.phase = "validate_response"
                request_id = response.headers.get("x-request-id") or response.headers.get(
                    "request-id", ""
                )
                return Receipt(
                    body=redact_credential(body.decode("utf-8", errors="replace"), config.api_key),
                    http_status=response.status_code,
                    provider_request_id=redact_credential(request_id, config.api_key)[:200] or None,
                )

    def validate(self, body):
        config = self.configuration
        try:
            response = json.loads(body)
            if config.operation == "embedding":
                embedding_vectors(config, response, expected=2)
                return {"embedding_dimensions": config.dimensions, "input_count": 2}
            if config.operation == "rerank":
                ranking = response if config.protocol == "cohere_v2" else response["output"]
                values = ranking["results"]
                indices = [entry["index"] for entry in values]
                if (
                    len(values) != 2
                    or any(type(i) is not int for i in indices)
                    or set(indices) != {0, 1}
                ):
                    raise ValueError("incomplete_ranking")
                if any(
                    type(entry["relevance_score"]) not in {int, float}
                    or not math.isfinite(entry["relevance_score"])
                    or not 0 <= entry["relevance_score"] <= 1
                    for entry in values
                ):
                    raise ValueError("invalid_ranking")
                return {"ranked_count": 2}
            choices = self.ocr_choices(response)
            if len(choices) != 1 or choices[0].get("finish_reason") != "stop":
                raise ValueError("incomplete_ocr")
            message = choices[0]["message"]
            if (message.get("tool_calls") or message.get("refusal")
                    or "".join(message["content"].split()) != "LEORNIAN123"):
                raise ValueError("fixed_ocr_sample_mismatch")
            return {"fixed_text_recognition": "verified", "layout_and_code_quality": "not_tested"}
        except (ValueError, TypeError, KeyError, IndexError, AttributeError):
            raise ModelProtocolError("invalid_material_probe_response") from None

    def ocr_choices(self, response):
        if self.configuration.protocol in NATIVE_CHAT:
            response = native_chat_receipt(self.configuration.protocol, response)
        return response["choices"]
