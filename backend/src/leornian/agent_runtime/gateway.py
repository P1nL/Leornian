import asyncio
import json
import time
from typing import Any
from urllib.parse import urlsplit

import httpx

from leornian.agent_runtime.call_diagnostics import DeliveryUnknown, observe_exchange
from leornian.agent_runtime.contracts import (
    Decision,
    ModelAvailability,
    Receipt,
    ToolCall,
)
from leornian.agent_runtime.course_prompt import SNAPSHOT_PREFIX
from leornian.agent_runtime.policies import (
    DEFAULT_RESPONSE_BYTE_LIMIT,
    allocate_output,
    fit_optional_history,
    resolve_policy,
)
from leornian.agent_runtime.streaming import CompletionStream, NativeCompletionStream
from leornian.agent_runtime.tools import REGISTRY
from leornian.agent_runtime.visible_thinking import VisibleThinking
from leornian.platform.config import Settings
from leornian.platform.model_network import (
    AsyncPinnedModelTransport,
    PinnedModelTransport,
    redact_credential,
    resolve_destination,
)
from leornian.shared_kernel.errors import BusinessError
from leornian.vendor.deeptutor.model_wire import (
    NATIVE_CHAT,
    cache_layout,
    chat_endpoint,
    chat_payload,
    compatible_chat_options,
    course_channel,
    native_chat_receipt,
    provider_headers,
)

TOOL = REGISTRY["learning_get_context"].wire()

_SSE_BYTE_MULTIPLIER = 16
_SSE_BYTE_CEILING = 64_000_000

_JSON_OUTPUT_INSTRUCTION = (
    "Final output contract: return exactly one complete JSON object matching the task's schema. "
    "Begin the final content with { and end with }. Put the actual answer in the appropriate "
    "JSON fields, with no Markdown fences or prose outside the object. Keep any reasoning in "
    "the separate reasoning channel; reasoning alone is not a final answer. "
    "The final content must contain the JSON object, never just whitespace."
)


class ModelProtocolError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class ChatCompletionsGateway:
    """Normalize the selected provider to the course runtime's completion contract."""

    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self.settings = settings
        self.transport = transport
        self._capability = None
        self._destination = None
        self.model_binding = None
        self.progress_callback = None
        self.thinking_callback = None
        self.operation_callback = None

    def policy(self, role):
        if self._capability is None:
            if self.settings.model_context_tokens and self.settings.model_max_output_tokens:
                self._capability = {
                    "context_window": self.settings.model_context_tokens,
                    "max_output_tokens": self.settings.model_max_output_tokens,
                    "source": self.settings.model_capacity_source,
                }
            else:
                self.require_ready()
                try:
                    with httpx.Client(
                        transport=self.transport or httpx.HTTPTransport(retries=0),
                        timeout=10,
                        follow_redirects=False,
                        trust_env=not self.settings.model_network_guard,
                    ) as client:
                        response = client.get(
                            self.settings.model_base_url + "/models",
                            headers={"Authorization": f"Bearer {self.settings.model_api_key}"},
                        )
                        response.raise_for_status()
                        model = next(
                            item
                            for item in response.json()["data"]
                            if item["id"] == self.settings.model_name
                        )
                        self._capability = {
                            "context_window": int(model["context_window"]),
                            "max_output_tokens": int(model["max_output_tokens"]),
                            "source": "provider-model-metadata",
                        }
                except (httpx.HTTPError, KeyError, ValueError, StopIteration):
                    raise BusinessError(
                        "model_unavailable",
                        "Channel capacity is unavailable; configure it explicitly.",
                    ) from None
        policy = resolve_policy(self.settings, role, self._capability)
        if shared_header := role.context_manifest.get("planning_shared_header"):
            policy["planning_shared_header"] = shared_header
        if any(role.context_manifest.get(key) for key in (
            "course_tool_mode", "planning_prompt_layout", "item_prompt_layout",
        )):
            policy["course_channel"] = course_channel(
                self.settings.model_protocol, self.endpoint, self.settings.model_name,
            )
        if self.settings.model_profile_timeout is not None:
            policy["timeout_seconds"] = self.settings.model_profile_timeout
        return policy

    def _transport(self, *, asynchronous=False):
        if not self.settings.model_network_guard:
            return self.transport or (
                httpx.AsyncHTTPTransport(retries=0)
                if asynchronous
                else httpx.HTTPTransport(retries=0)
            )
        if self._destination is None:
            self._destination = resolve_destination(
                self.settings.model_base_url, self.settings.model_local_endpoint
            )
        factory = AsyncPinnedModelTransport if asynchronous else PinnedModelTransport
        return factory(self.settings.model_base_url, self._destination, self.transport)

    def availability(self) -> ModelAvailability:
        url = urlsplit(self.settings.model_base_url)
        safe_url = (
            (
                url.scheme == "https"
                or (url.scheme == "http" and url.hostname in {"127.0.0.1", "localhost", "::1"})
            )
            and bool(url.hostname)
            and not (url.username or url.password or url.query or url.fragment)
        )
        ready = bool(
            self.settings.model_enabled
            and safe_url
            and self.settings.model_name.strip()
            and self.settings.model_api_key.strip()
        )
        return ModelAvailability(
            ready=ready, reason="ready" if ready else "not_configured",
            protocol=self.settings.model_protocol,
        )

    def require_ready(self) -> None:
        if not self.availability().ready:
            raise BusinessError(
                "model_unavailable", "Configure and explicitly enable a Leornian model."
            )

    @property
    def endpoint(self) -> str:
        return self.settings.model_channel.endpoint or chat_endpoint(
            self.settings.model_protocol, self.settings.model_base_url,
        )

    def request(
        self,
        messages: list[dict[str, Any]],
        *,
        require_tool: bool,
        allowed_tools: tuple[str, ...] = ("learning_get_context",),
        json_output: bool = False,
        final_json_content: bool = False,
        output_tokens: int | None = None,
        policy: dict | None = None,
        optional_history: list | None = None,
        project_context=None,
        finalize_context=None,
        snapshot_breakpoints=False,
        ordered_system=False,
        separate_system=False,
    ) -> dict[str, Any]:
        self.require_ready()
        protocol = self.settings.model_protocol
        request = {
            "model": self.settings.model_name,
            "messages": messages,
            "max_tokens": policy["max_output_tokens"]
            if policy
            else (output_tokens or (2400 if json_output else 1200)),
            "stream": True,
        }
        if protocol in NATIVE_CHAT:
            request["_wire_protocol"] = protocol + ".v1"
            if (ordered_system or separate_system) and course_channel(
                protocol, self.endpoint, request["model"],
            )["ordered_system"]:
                if ordered_system:
                    request["_ordered_system"] = True
                if separate_system:
                    request["_separate_system"] = True
        elif protocol == "dashscope" or urlsplit(self.settings.model_base_url).hostname in {
            "api.openai.com", "api.deepseek.com",
        }:
            request["stream_options"] = {"include_usage": True}
        thinking = policy.get("thinking") if policy else self.settings.model_thinking
        if thinking and not (policy and policy.get("provider_default_effort")):
            if thinking not in {"enabled", "disabled"}:
                raise ModelProtocolError("unsupported_thinking_mode")
            if thinking == "enabled" and policy is None:
                raise ModelProtocolError("thinking_policy_required")
            if "/compatible-mode/" in self.settings.model_base_url:
                request["enable_thinking"] = thinking == "enabled"
            else:
                request["thinking"] = {"type": thinking}
        if policy and policy.get("reasoning_effort"):
            request["reasoning_effort"] = policy["reasoning_effort"]
        if allowed_tools:
            if any(name not in REGISTRY for name in allowed_tools):
                raise ModelProtocolError("tool_not_allowed")
            shared_definition = {
                "prepare_learning_composition", "get_learning_component_contracts",
            } <= set(allowed_tools)
            request["tools"] = [
                REGISTRY[name].wire(shared_composition=shared_definition)
                for name in allowed_tools
            ]
            if (not require_tool and (policy or {}).get("course_channel", {}).get("tool_mode")
                    == "native" and protocol == "openai_responses"):
                deferred = [name for name in allowed_tools if REGISTRY[name].effect != "read"]
                if deferred:
                    request["_deferred_tools"] = deferred
            # DeepSeek thinking supports auto, not required/named forced tool choice.
            # Omission uses auto when tools are present; do not silently disable thinking.
            if thinking != "enabled":
                request["tool_choice"] = (
                    {"type": "function", "function": {"name": allowed_tools[0]}}
                    if require_tool
                    else "auto"
                )
        if json_output:
            request["response_format"] = {"type": "json_object"}
            if (protocol in {"openai_responses", "azure_openai"}
                    and urlsplit(self.endpoint).hostname != "api.deepseek.com"):
                # Responses validates input separately from top-level instructions.
                request["_json_input"] = True
        if json_output or final_json_content:
            # A tool-capable teaching turn can still require JSON in its final answer.
            request["messages"] = [dict(message) for message in messages]
            if messages and messages[0]["role"] == "system" and isinstance(
                messages[0].get("content"), str
            ):
                suffix = "\n\n" + _JSON_OUTPUT_INSTRUCTION
                first = request["messages"][0]
                if boundary := (policy or {}).get("planning_shared_header"):
                    # The catalog differs between discussion and design. Put the shared
                    # JSON contract ahead of it, including when replaying the author's head.
                    head, rest = first["content"][:boundary], first["content"][boundary:]
                    if not rest.startswith(_JSON_OUTPUT_INSTRUCTION):
                        first["content"] = head + _JSON_OUTPUT_INSTRUCTION + "\n" + rest
                elif not first["content"].endswith(suffix):
                    first["content"] += suffix
            else:
                request["messages"].insert(
                    0, {"role": "system", "content": _JSON_OUTPUT_INSTRUCTION},
                )
        if policy:
            try:
                request["messages"] = protocol_messages(
                    request["messages"], thinking=thinking, tools=bool(allowed_tools),
                    protocol=protocol,
                )
                if project_context:
                    request = project_context(request, policy)
                if finalize_context:
                    request = finalize_context(request)
                history = [
                    protocol_messages(
                        pair, thinking=thinking, tools=bool(allowed_tools), protocol=protocol
                    )
                    for pair in optional_history or []
                ]
                request = fit_optional_history(request, history, policy)
                request = allocate_output(request, policy)
            except BusinessError:
                raise ModelProtocolError("context_too_large") from None
        else:
            if finalize_context:
                request = finalize_context(request)
            if len(json.dumps(request, ensure_ascii=False).encode()) > 64000:
                raise ModelProtocolError("context_too_large")
        snapshot = (snapshot_breakpoints and len(request["messages"]) >= 3
                    and isinstance(request["messages"][1].get("content"), str)
                    and request["messages"][1]["content"].startswith(SNAPSHOT_PREFIX))
        stage = (policy or {}).get("stage")
        if snapshot or ordered_system or separate_system or stage in {
            "item_review.v1", "item_author.v1",
        }:
            cache_layout(request, protocol, self.endpoint, snapshot=snapshot, stage=stage)
        if protocol not in NATIVE_CHAT and self.settings.model_network_guard:
            compatible_chat_options(
                request, self.settings.model_base_url, protocol,
                None if policy and policy.get("provider_default_effort") else thinking,
            )
        return request

    def _receipt(self, body, status, request_id, timing, *, streamed=False):
        # Compatible gateways may echo rejected credentials in an error or request ID.
        request_id = request_id or ""
        extra_values = self.settings.model_channel.sensitive_values()
        for secret in (self.settings.model_api_key, *extra_values):
            body = redact_credential(body, secret)
            request_id = redact_credential(request_id, secret)
        return Receipt(
            body=body,
            http_status=status,
            timing=timing,
            response_streamed=streamed,
            provider_request_id=request_id[:200] or None,
        )

    def _completion_stream(self, request, trace):
        thinking = VisibleThinking(
            self.thinking_callback, secret=self.settings.model_api_key,
            extra_secrets=self.settings.model_channel.sensitive_values(),
            messages=request.get("messages", ()),
        ) if self.thinking_callback else None
        observer = CompletionStream(
            self.progress_callback, thinking, self.operation_callback, on_output=trace.output_delta,
        )
        if self.settings.model_protocol in NATIVE_CHAT:
            return NativeCompletionStream(self.settings.model_protocol, observer)
        return observer

    def _response_stream(self, request, response, body_limit, trace):
        if response.is_success and "text/event-stream" in response.headers.get("content-type", ""):
            stream_limit = max(
                body_limit, min(body_limit * _SSE_BYTE_MULTIPLIER, _SSE_BYTE_CEILING)
            )
            return self._completion_stream(request, trace), stream_limit
        return None, body_limit

    @staticmethod
    def _receive_response_chunk(chunk, stream, chunks, limit, trace):
        trace.received(chunk)
        if trace.received_bytes > limit:
            raise DeliveryUnknown("response_too_large")
        if stream is None:
            chunks.extend(chunk)
            return False
        try:
            stream.feed(chunk)
        except (ValueError, KeyError, TypeError):
            raise DeliveryUnknown("invalid_completion_stream") from None
        # Native protocols carry the complete receipt in a terminal event. Waiting for
        # a later socket close can lose it when a proxy stalls after that event.
        return isinstance(stream, NativeCompletionStream) and stream.terminal is not None

    def send(self, endpoint: str, request: dict[str, Any], *, policy=None) -> Receipt:
        wire = self.check_destination(endpoint, request)
        headers = provider_headers(
            self.settings.model_protocol, endpoint, self.settings.model_api_key,
        )
        self.settings.model_channel.apply(headers, self.settings.model_api_key)
        timeout = policy["timeout_seconds"] if policy else self.settings.model_timeout
        connect = policy["connect_timeout_seconds"] if policy else 10
        with observe_exchange("chat", timeout=timeout, connect_timeout=connect,
                              streaming=request.get("stream") is True) as trace:
            if policy:
                return asyncio.run(self._send_with_deadline(
                    endpoint, request, wire, headers, policy, trace
                ))
            with (
                httpx.Client(
                    transport=self._transport(),
                    timeout=httpx.Timeout(timeout, connect=connect),
                    follow_redirects=False,
                    trust_env=not self.settings.model_network_guard,
                ) as client,
                client.stream(
                    "POST",
                    endpoint,
                    json=wire,
                    headers=headers,
                    extensions={"trace": trace.trace},
                ) as response,
            ):
                trace.headers(response.status_code)
                chunks = bytearray()
                stream, limit = self._response_stream(
                    request, response, DEFAULT_RESPONSE_BYTE_LIMIT, trace
                )
                for chunk in response.iter_bytes():
                    complete = self._receive_response_chunk(chunk, stream, chunks, limit, trace)
                    if time.monotonic() - trace.started > timeout:
                        raise DeliveryUnknown("response_deadline_exceeded")
                    if complete:
                        break
                trace.phase = "validate_response"
                return self._receipt(
                    self._stream_body(stream, chunks, response.is_success),
                    response.status_code,
                    response.headers.get("x-request-id") or response.headers.get("request-id"),
                    trace.model_timing(), streamed=stream is not None,
                )

    async def _send_with_deadline(self, endpoint, request, wire, headers, policy, trace):
        async with (
            asyncio.timeout(policy["timeout_seconds"]),
            httpx.AsyncClient(
                transport=self._transport(asynchronous=True),
                timeout=httpx.Timeout(
                    policy["timeout_seconds"], connect=policy["connect_timeout_seconds"]
                ),
                follow_redirects=False,
                trust_env=not self.settings.model_network_guard,
            ) as client,
            client.stream(
                "POST",
                endpoint,
                json=wire,
                headers=headers,
                extensions={"trace": trace.async_trace},
            ) as response,
        ):
            trace.headers(response.status_code)
            chunks = bytearray()
            stream, limit = self._response_stream(
                request, response, policy["response_bytes"], trace,
            )
            async for chunk in response.aiter_bytes():
                if self._receive_response_chunk(chunk, stream, chunks, limit, trace):
                    break
            trace.phase = "validate_response"
            return self._receipt(
                self._stream_body(stream, chunks, response.is_success),
                response.status_code,
                response.headers.get("x-request-id") or response.headers.get("request-id"),
                trace.model_timing(), streamed=stream is not None,
            )

    def _stream_body(self, stream, chunks, success):
        if stream is None:
            body = chunks.decode("utf-8", errors="replace")
            if success and self.settings.model_protocol in NATIVE_CHAT:
                try:
                    return json.dumps(native_chat_receipt(
                        self.settings.model_protocol, json.loads(body),
                    ), ensure_ascii=False)
                except (ValueError, KeyError, TypeError, AttributeError):
                    return '{"error":{"code":"invalid_native_model_response"}}'
            return body
        try:
            return stream.body()
        except (ValueError, KeyError, TypeError, AttributeError):
            raise DeliveryUnknown("incomplete_completion_stream") from None

    def check_destination(self, endpoint: str, request: dict[str, Any]) -> dict:
        self.require_ready()
        # Fail before dispatch if a prepared request belongs to a previous configuration.
        if endpoint != self.endpoint or request.get("model") != self.settings.model_name:
            raise ModelProtocolError("provider_configuration_changed")
        protocol = self.settings.model_protocol
        if protocol in NATIVE_CHAT and request.get("_wire_protocol") != protocol + ".v1":
            raise ModelProtocolError("provider_configuration_changed")
        if (request.get("_deferred_tools") and
                course_channel(protocol, endpoint, request["model"])["tool_mode"] != "native"):
            raise ModelProtocolError("provider_configuration_changed")
        try:
            wire = chat_payload(protocol, request)
        except (ValueError, KeyError, TypeError, AttributeError):
            raise ModelProtocolError("incompatible_provider_request") from None
        if self.settings.model_network_guard and self._destination is None:
            self._destination = resolve_destination(
                self.settings.model_base_url, self.settings.model_local_endpoint
            )
        return wire


def protocol_messages(
    messages: list[dict], *, thinking: str | None, tools: bool, protocol="chat_completions"
) -> list[dict]:
    result = []
    for message in messages:
        message = dict(message)
        if (message.get("_provider_state") or {}).get("protocol") != protocol:
            message.pop("_provider_state", None)
        if thinking == "enabled" and tools and message["role"] == "assistant":
            # A genuinely old non-thinking reply may have no reasoning. Null is supported;
            # recorded thinking replies are hydrated from their exact accepted receipt.
            message.setdefault("reasoning_content", None)
        elif thinking != "enabled" or not tools:
            message.pop("reasoning_content", None)
        result.append(message)
    return result


def parse_decision(
    body: str,
    *,
    max_chars: int = 16000,
    thinking_tools: bool = False,
    recover_arguments: bool = False,
    native_wire: str | None = None,
) -> Decision:
    try:
        response = json.loads(body)
        choices = response["choices"]
        if len(choices) != 1:
            raise ValueError("one choice required")
        choice = choices[0]
        if choice.get("finish_reason") == "length":
            raise ModelProtocolError("output_truncated")
        message = choice["message"]
        if message.get("role") != "assistant" or message.get("refusal"):
            raise ValueError("not a teaching response")
        calls = message.get("tool_calls") or []
        if (len(calls) > 2 and not recover_arguments) or choice.get("finish_reason") not in {
            "stop",
            "tool_calls",
        }:
            raise ValueError("incomplete response")
        tools = []
        for call in calls:
            function = call["function"]
            if call.get("type") != "function" or not isinstance(call["id"], str) or not call["id"]:
                raise ValueError("invalid tool id")
            try:
                arguments = json.loads(function["arguments"])
                if not isinstance(arguments, dict):
                    raise ValueError("arguments must be an object")
            except ValueError:
                if not recover_arguments:
                    raise
                arguments = function["arguments"]
            tools.append(
                ToolCall(
                    id=call["id"],
                    name=function["name"],
                    arguments=arguments,
                )
            )
        if len({call.id for call in tools}) != len(tools):
            raise ValueError("duplicate tool ids")
        content = message.get("content")
        if content is not None and not isinstance(content, str):
            raise ValueError("invalid content")
        if not tools and (not content or not content.strip()):
            raise ModelProtocolError("empty_model_response")
        if not tools and len(content) > max_chars:
            raise ValueError("oversized answer")
        if "reasoning_content" in message and not isinstance(
            message["reasoning_content"], (str, type(None))
        ):
            raise ValueError("invalid reasoning")
        if thinking_tools and tools and "reasoning_content" not in message:
            raise ValueError("missing tool reasoning")
        assistant = {"role": "assistant", "content": content if content is not None else ""}
        for key in ("reasoning_content", "tool_calls"):
            if key in message:
                assistant[key] = message[key]
        state = message.get("_provider_state")
        if native_wire and tools and isinstance(state, dict):
            if native_wire == str(state.get("protocol")) + ".v1":
                assistant["_provider_state"] = state
        return Decision(content=content, tools=tools, assistant_message=assistant)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        raise ModelProtocolError("invalid_model_response") from None


def validate_tools(
    decision: Decision,
    allowed: tuple[str, ...],
    *,
    request: dict | None = None,
    recover_arguments: bool = False,
) -> None:
    if request is not None:
        advertised = {tool["function"]["name"] for tool in request.get("tools", [])}
        allowed = tuple(name for name in allowed if name in advertised)
    for call in decision.tools:
        if call.name not in allowed or call.name not in REGISTRY:
            raise ModelProtocolError("tool_not_allowed")
        if recover_arguments:
            continue
        try:
            REGISTRY[call.name].validate(call.arguments)
        except ValueError:
            raise ModelProtocolError("invalid_tool_arguments") from None
