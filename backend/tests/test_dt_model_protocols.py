import json
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from uuid import uuid4

import httpx
import pytest
from test_tutor_runtime import setup_tutor as setup_tutor

from leornian.agent_runtime.contracts import RoleSpec
from leornian.agent_runtime.course_prompt import SNAPSHOT_PREFIX
from leornian.agent_runtime.gateway import (
    ChatCompletionsGateway,
    DeliveryUnknown,
    ModelProtocolError,
    parse_decision,
    validate_tools,
)
from leornian.agent_runtime.loop import AgentLoop
from leornian.bootstrap.model_configuration import ModelConfigurationWorkflow
from leornian.bootstrap.tutor import TutorWorkflow
from leornian.modules.tutor.contracts import TurnInput
from leornian.platform.config import Settings
from leornian.platform.material_models import MaterialModelGateway
from leornian.platform.model_contracts import (
    ModelConnectionInput,
    ModelConnectionPatch,
    ModelProfileInput,
)
from leornian.platform.model_probes import MaterialProbeGateway
from leornian.platform.models import MaterialProbeConfiguration
from leornian.shared_kernel.errors import BusinessError
from leornian.vendor.deeptutor.model_wire import course_channel


def responses_user_texts(wire):
    """Read user data independently of ordered system instructions and tool results."""
    for item in wire["input"]:
        if item.get("role") != "user":
            continue
        content = item["content"]
        if isinstance(content, str):
            yield content
        else:
            yield "".join(block["text"] for block in content if block["type"] == "input_text")


def responses_result(content=None, *, output=None):
    return {
        "id": "resp-course",
        "status": "completed",
        "output": output if output is not None else [{
            "type": "message", "role": "assistant", "content": [
                {"type": "output_text", "text": content},
            ],
        }],
        "usage": {"input_tokens": 11, "output_tokens": 5, "total_tokens": 16},
    }


def sse_response(*events):
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, content="".join(
        "data: " + json.dumps(event, ensure_ascii=False) + "\r\n\r\n" for event in events
    ).encode())


def native_gateway(protocol, model, handle):
    settings = Settings(
        model_enabled=True, model_base_url="http://127.0.0.1:9/v1",
        model_name=model, model_api_key="local-test-native-key", model_protocol=protocol,
        model_thinking="enabled", model_context_tokens=65536, model_max_output_tokens=8192,
        model_network_guard=True, model_local_endpoint=True,
    )
    return ChatCompletionsGateway(settings, httpx.MockTransport(handle))


@pytest.mark.parametrize(("protocol", "base", "explicit"), [
    ("anthropic", "https://api.anthropic.com", True),
    ("anthropic", "https://compatible.invalid/v1", False),
    ("openai_responses", "https://compatible.invalid/v1", False),
    ("chat_completions", "https://compatible.invalid/v1", False),
])
def test_snapshot_breakpoints_follow_endpoint_capability_not_model_name(protocol, base, explicit):
    settings = Settings(model_enabled=True, model_name="arbitrary", model_api_key="test",
                        model_protocol=protocol, model_base_url=base, model_thinking="")
    gateway = ChatCompletionsGateway(settings)
    messages = [{"role": "system", "content": "policy"},
                {"role": "user", "content": SNAPSHOT_PREFIX + '{"node":{}}'},
                {"role": "user", "content": "today"},
                {"role": "assistant", "content": None, "tool_calls": [
                    {"id": "call1", "type": "function",
                     "function": {"name": "lookup", "arguments": "{}"}},
                ]}, {"role": "tool", "tool_call_id": "call1", "content": "result"}]
    for enabled in (False, True):
        prepared = gateway.request(messages, require_tool=False, snapshot_breakpoints=enabled)
        wire = gateway.check_destination(gateway.endpoint, prepared)
        assert "_snapshot_breakpoints" not in wire
        if explicit and enabled:
            marker = {"type": "ephemeral"}
            assert wire["system"][0]["cache_control"] == marker
            assert wire["messages"][0]["content"][0]["cache_control"] == marker
            assert "cache_control" not in wire["messages"][0]["content"][1]
            assert wire["messages"][-1]["content"][0]["cache_control"] == marker
        else:
            assert "cache_control" not in json.dumps(wire)


@pytest.mark.parametrize(("protocol", "base", "model", "marker"), [
    ("anthropic", "https://api.anthropic.com", "claude-sonnet-4", "cache_control"),
    ("dashscope", "https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen4-max",
     "prompt_cache_breakpoint"),
    ("chat_completions", "https://dashscope-intl.aliyuncs.com/compatible-mode/v1", "kimi-k3",
     "prompt_cache_breakpoint"),
    ("dashscope", "https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-plus",
     "cache_control"),
    ("dashscope", "https://dashscope.aliyuncs.com/compatible-mode/v1", "glm-5.1", "cache_control"),
    ("dashscope", "https://dashscope-us.aliyuncs.com/compatible-mode/v1", "glm-5.1", None),
    ("dashscope", "https://dashscope.aliyuncs.com/compatible-mode/v1", "unknown", None),
    ("chat_completions", "https://proxy.invalid/compatible-mode/v1", "qwen4-max", None),
    ("chat_completions", "https://api.deepseek.com", "deepseek-v4-pro", None),
    ("chat_completions", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini", None),
    ("chat_completions", "https://api.openai.com/v1", "gpt-5", None),
])
def test_item_review_wire_shares_only_the_common_candidate(protocol, base, model, marker):
    settings = Settings(model_enabled=True, model_name=model, model_api_key="test",
                        model_protocol=protocol, model_base_url=base, model_thinking="",
                        model_context_tokens=65536, model_max_output_tokens=8192)
    gateway = ChatCompletionsGateway(settings)
    heads = []
    for reviewer in ("technical", "difficulty"):
        data = json.dumps({"candidate": {"items": ["same"]}, "review_role": reviewer,
                           "review_focus": "inspect"}, separators=(",", ":"))
        messages = [{"role": "system", "content": "rules"}, {"role": "user", "content": data}]
        policy = gateway.policy(RoleSpec(messages=messages, policy_version="item_review.v1"))
        request = gateway.request(messages, require_tool=False, allowed_tools=(), policy=policy)
        wire = gateway.check_destination(gateway.endpoint, request)
        assert wire == gateway.check_destination(gateway.endpoint, request)
        assert request["messages"] == messages
        assert not any(field.startswith("_") for field in wire)
        if marker:
            head, tail = wire["messages"][-1]["content"]
            assert head["text"] + tail["text"] == data
            assert marker in head and marker not in tail and reviewer in tail["text"]
            heads.append(head)
        else:
            assert "cache_control" not in json.dumps(wire)
            assert "prompt_cache_breakpoint" not in json.dumps(wire)
    if marker:
        assert heads[0] == heads[1]


@pytest.mark.parametrize(("protocol", "base", "ordered"), [
    ("openai_responses", "https://api.openai.com/v1", True),
    ("azure_openai", "https://training.openai.azure.com", True),
    ("openai_responses", "https://api.deepseek.com", True),
    ("openai_responses", "https://proxy.invalid/v1", False),
])
def test_planning_role_order_follows_responses_endpoint(protocol, base, ordered):
    gateway = ChatCompletionsGateway(Settings(
        model_enabled=True, model_name="custom", model_api_key="test", model_thinking="",
        model_protocol=protocol, model_base_url=base,
    ))
    messages = [{"role": "system", "content": "common"},
                {"role": "user", "content": "evidence"},
                {"role": "system", "content": "private role"},
                {"role": "user", "content": "task"}]
    request = gateway.request(messages, require_tool=False, allowed_tools=(), separate_system=True)
    wire = gateway.check_destination(gateway.endpoint, request)
    assert (wire["instructions"] == "common") is ordered
    assert [entry["role"] for entry in wire["input"]] == (
        ["user", "system", "user"] if ordered else ["user", "user"]
    )
    structured = gateway.request(
        messages, require_tool=False, allowed_tools=(), json_output=True, separate_system=True,
    )
    json_wire = gateway.check_destination(gateway.endpoint, structured)
    assert json_wire["text"]["format"] == {"type": "json_object"}
    expected = list(wire["input"])
    if base != "https://api.deepseek.com":
        expected.insert(0, {"role": "system", "content": "Return a JSON object."})
    assert json_wire["input"] == expected
    assert "_json_input" not in json_wire


def test_anthropic_stream_replays_signed_thinking_and_tool_result():
    requests, stages = [], []
    signed = {"type": "thinking", "thinking": "private", "signature": "signature"}

    def handle(request):
        assert request.url.path == "/v1/messages"
        assert request.headers["x-api-key"] == "local-test-native-key"
        assert request.headers["anthropic-version"] == "2023-06-01"
        assert "authorization" not in request.headers
        requests.append(json.loads(request.content))
        return sse_response(
            {"type": "message_start", "message": {"id": "msg_course", "usage": {
                "input_tokens": 10, "cache_read_input_tokens": 20,
            }}},
            {"type": "content_block_start", "index": 0,
             "content_block": {"type": "thinking", "thinking": "", "signature": ""}},
            {"type": "content_block_delta", "index": 0,
             "delta": {"type": "thinking_delta", "thinking": signed["thinking"]}},
            {"type": "content_block_delta", "index": 0,
             "delta": {"type": "signature_delta", "signature": signed["signature"]}},
            {"type": "content_block_stop", "index": 0},
            {"type": "content_block_start", "index": 1, "content_block": {
                "type": "tool_use", "id": "toolu_course",
                "name": "learning_get_context", "input": {},
            }},
            {"type": "content_block_delta", "index": 1,
             "delta": {"type": "input_json_delta", "partial_json": "{}"}},
            {"type": "content_block_stop", "index": 1},
            {"type": "message_delta", "delta": {"stop_reason": "tool_use"},
             "usage": {"output_tokens": 7}},
            {"type": "message_stop"},
        )

    gateway = native_gateway("anthropic", "claude-sonnet-4-5", handle)
    gateway.progress_callback = stages.append
    messages = [
        {"role": "system", "content": "Use course context."},
        {"role": "user", "content": "Where do I start?"},
    ]
    role = RoleSpec(messages=messages)
    policy = gateway.policy(role)
    request = gateway.request(messages, require_tool=True, policy=policy)
    receipt = gateway.send(gateway.endpoint, request, policy=policy)
    assert requests[0]["system"] == messages[0]["content"]
    assert requests[0]["tools"][0]["name"] == "learning_get_context"
    assert requests[0]["tool_choice"] == {"type": "auto"}
    assert stages == ["thinking"]
    assert json.loads(receipt.body)["usage"]["prompt_tokens"] == 30
    assert receipt.timing.ttft_seconds is not None and receipt.timing.generation_seconds is None
    decision = parse_decision(receipt.body, thinking_tools=True, native_wire="anthropic.v1")
    assert decision.tools[0].id == "toolu_course"
    assert signed["signature"] not in decision.model_dump_json()

    messages += [
        decision.assistant_message,
        {"role": "tool", "tool_call_id": decision.tools[0].id, "content": '{"goal":"Python"}'},
    ]
    continuation = gateway.request(messages, require_tool=False, policy=gateway.policy(role))
    wire = gateway.check_destination(gateway.endpoint, continuation)
    assert wire["messages"][-2]["content"][0] == signed
    assert wire["messages"][-1]["content"] == [
        {"type": "tool_result", "tool_use_id": "toolu_course", "content": '{"goal":"Python"}'},
    ]


@pytest.mark.parametrize(("field", "kind", "delta_count"), [
    ("content", "reasoning_text", 2),
    ("summary", "summary_text", 1),
    ("content", "reasoning_text", 0),
])
def test_responses_publishes_and_records_readable_thinking(field, kind, delta_count):
    first = "先区分循环条件。"
    second = "再用短例子说明。"
    private = "private-provider-instruction\n"
    reasoning = private + first + second
    chunks = [private + first, second][:delta_count]
    delta_type = (
        "response.reasoning_summary_text.delta" if field == "summary"
        else "response.reasoning_text.delta"
    )
    response = responses_result("公开回复。")
    response["output"].insert(0, {
        "type": "reasoning", "encrypted_content": "opaque-state",
        field: [{"type": kind, "text": reasoning}],
    })
    gateway = native_gateway("openai_responses", "fixture", lambda _request: sse_response(
        *({"type": delta_type, "delta": chunk} for chunk in chunks),
        {"type": "response.output_text.delta", "delta": "公开回复。"},
        {"type": "response.completed", "response": response},
    ))
    published = []
    gateway.thinking_callback = published.append
    request = gateway.request(
        [], require_tool=False, allowed_tools=(), policy=gateway.policy(RoleSpec(messages=[])),
    )
    receipt = gateway.send(gateway.endpoint, request)
    message = json.loads(receipt.body)["choices"][0]["message"]
    assert message["reasoning_content"] == reasoning
    assert "".join(published).split() == [first, second]
    assert "opaque-state" not in receipt.body


@pytest.mark.parametrize("with_policy", [False, True])
def test_native_terminal_receipt_does_not_wait_for_gateway_disconnect(with_policy):
    class StalledAfterReceipt(httpx.SyncByteStream, httpx.AsyncByteStream):
        def __iter__(self):
            yield sse_response({
                "type": "response.completed", "response": responses_result("done"),
            }).content
            raise httpx.ReadTimeout("Proxy held the completed stream open")

        async def __aiter__(self):
            for chunk in self:
                yield chunk

    def handle(_):
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, stream=StalledAfterReceipt(),
        )

    gateway = native_gateway("openai_responses", "fixture", handle)
    messages = [{"role": "user", "content": "Respond."}]
    policy = gateway.policy(RoleSpec(messages=messages))
    request = gateway.request(messages, require_tool=False, allowed_tools=(), policy=policy)
    receipt = gateway.send(gateway.endpoint, request, policy=policy if with_policy else None)
    assert json.loads(receipt.body)["choices"][0]["message"]["content"] == "done"


def test_responses_stream_without_terminal_is_unknown_and_only_posts_once():
    paths = []

    def handle(request):
        paths.append(request.url.path)
        wire = json.loads(request.content)
        assert wire.get("store") is False and wire.get("max_output_tokens")
        assert wire["text"] == {"format": {"type": "json_object"}}
        assert "messages" not in wire
        return sse_response({"type": "response.output_text.delta", "delta": '{"ok": true}'})

    gateway = native_gateway("openai_responses", "fixture", handle)
    messages = [{"role": "user", "content": "Return JSON."}]
    policy = gateway.policy(RoleSpec(messages=messages))
    request = gateway.request(
        messages, require_tool=False, allowed_tools=(), policy=policy, json_output=True,
    )
    with pytest.raises(DeliveryUnknown):
        gateway.send(gateway.endpoint, request, policy=policy)
    assert paths == ["/v1/responses"]


@pytest.mark.parametrize("argument_delta", [False, True])
def test_responses_tool_timing_does_not_count_terminal_replay(argument_delta):
    events = ([{"type": "response.function_call_arguments.delta", "delta": "{}"}]
              if argument_delta else [])
    events.append({"type": "response.completed", "response": responses_result(output=[
        {"type": "reasoning", "summary": [{"type": "summary_text", "text": "Summary"}]},
        {"type": "function_call", "call_id": "tool-1", "name": "read", "arguments": "{}"},
    ])})
    gateway = native_gateway("openai_responses", "fixture", lambda _: sse_response(*events))
    request = gateway.request([], require_tool=False, policy=gateway.policy(RoleSpec(messages=[])))
    receipt = gateway.send(gateway.endpoint, request)
    assert (receipt.timing.ttft_seconds is not None) == argument_delta
    assert receipt.timing.generation_seconds is None


def test_responses_discovery_preserves_server_history_and_local_tool_authority():
    output = [
        {"type": "tool_search_call", "id": "s1", "execution": "server", "arguments": {}},
        {"type": "tool_search_output", "id": "s2", "execution": "server", "tools": []},
        {"type": "function_call", "call_id": "t1", "name": "learning_get_context",
         "arguments": "{}"},
    ]
    gateway = native_gateway("openai_responses", "gpt-5.4", lambda _: httpx.Response(
        200, json=responses_result(output=output),
    ))
    gateway.settings = replace(gateway.settings, model_base_url="https://api.openai.com/v1",
                               model_network_guard=False)
    role = RoleSpec(messages=[], context_manifest={"course_tool_mode": "native"})
    policy = gateway.policy(role)
    tools = ("learning_get_context", "prepare_learning_composition")
    request = gateway.request([], policy=policy, require_tool=False, allowed_tools=tools)
    wire = gateway.check_destination(gateway.endpoint, request)
    assert "defer_loading" not in wire["tools"][0]
    assert wire["tools"][1]["defer_loading"] and wire["tools"][2] == {"type": "tool_search"}
    receipt = gateway.send(gateway.endpoint, request, policy=policy)
    decision = parse_decision(receipt.body, native_wire=request["_wire_protocol"])
    assert [call.name for call in decision.tools] == ["learning_get_context"]
    with pytest.raises(ModelProtocolError, match="tool_not_allowed"):
        validate_tools(decision, tools[1:], request=request)
    messages = [decision.assistant_message, {"role": "tool", "tool_call_id": "t1", "content": "{}"}]
    follow = gateway.request(messages, policy=policy, require_tool=False, allowed_tools=tools)
    assert gateway.check_destination(gateway.endpoint, follow)["input"][:-1] == output
    proxy = ChatCompletionsGateway(replace(gateway.settings, model_base_url="https://proxy.invalid"))
    assert proxy.policy(role)["course_channel"]["tool_mode"] == "grouped"
    with pytest.raises(ModelProtocolError, match="provider_configuration_changed"):
        proxy.check_destination(proxy.endpoint, request)


def test_fixed_tool_cache_and_thinking_controls_are_scoped_to_actual_channel():
    official = course_channel(
        "anthropic", "https://api.anthropic.com/v1/messages", "claude-opus-4-7",
    )
    assert official["tool_mode"] == "fixed" and official["cache"] == "explicit"
    assert official["reasoning_control"] == "adaptive"
    proxy = course_channel("anthropic", "https://proxy.invalid/v1/messages", "claude-opus-4-7")
    assert proxy["tool_mode"] == "grouped" and proxy["cache"] == "prefix"
    deepseek = course_channel("openai_responses", "https://api.deepseek.com/responses", "gpt-5.4")
    assert deepseek["tool_mode"] == "grouped" and deepseek["ordered_system"]


def test_azure_openai_uses_v1_responses_and_resource_api_key():
    def handle(request):
        assert request.url.path == "/openai/v1/responses"
        assert not request.url.query
        assert request.headers["api-key"] == "local-test-native-key"
        assert "authorization" not in request.headers
        return httpx.Response(200, json=responses_result("A complete Azure response."))

    gateway = native_gateway("azure_openai", "azure-deployment", handle)
    gateway.settings = replace(
        gateway.settings,
        model_base_url="http://127.0.0.1:9/openai/deployments/azure-deployment/chat/completions",
    )
    messages = [{"role": "user", "content": "Use the fixed deployment."}]
    policy = gateway.policy(RoleSpec(messages=messages))
    request = gateway.request(messages, require_tool=False, allowed_tools=(), policy=policy)
    receipt = gateway.send(gateway.endpoint, request, policy=policy)
    assert parse_decision(receipt.body).content == "A complete Azure response."


def test_owned_standard_chat_omits_another_providers_thinking_fields():
    settings = Settings(
        model_enabled=True, model_base_url="https://models.example.test/v1",
        model_name="standard-chat", model_api_key="fixture-api-key", model_thinking="enabled",
        model_context_tokens=65536, model_max_output_tokens=8192, model_network_guard=True,
    )
    gateway = ChatCompletionsGateway(settings)
    messages = [
        {"role": "user", "content": "Explain variables."},
        {"role": "assistant", "content": "A variable is a name.", "reasoning_content": "private"},
        {"role": "user", "content": "Give an example."},
    ]
    policy = gateway.policy(RoleSpec(messages=messages))
    request = gateway.request(messages, require_tool=False, policy=policy)
    assert "thinking" not in request and "enable_thinking" not in request
    assert request["messages"][1] == {"role": "assistant", "content": "A variable is a name."}
    assert messages[1]["reasoning_content"] == "private"


@pytest.mark.parametrize(
    "protocol,name,endpoint,auth",
    [
        ("cohere_v2", "embed-v4.0", "/v2/embed", "authorization"),
        ("gemini_embedding", "gemini-embedding-2",
         "/v1beta/models/gemini-embedding-2:batchEmbedContents", "x-goog-api-key"),
        ("jina_embedding", "jina-embeddings-v3", "/v1/embeddings", "authorization"),
        ("nvidia_embedding", "nvidia/nemotron-3.5-embed-8b", "/v1/embeddings", "authorization"),
        ("ollama_embedding", "nomic-embed-text", "/api/embed", None),
        ("dashscope", "qwen3-vl-embedding",
         "/api/v1/services/embeddings/multimodal-embedding/multimodal-embedding", "authorization"),
        ("azure_openai", "azure-vectors", "/openai/v1/embeddings", "api-key"),
    ],
)
def test_material_embedding_role_and_connection_probe_share_wire_protocol(
    protocol, name, endpoint, auth, monkeypatch,
):
    monkeypatch.setattr("leornian.platform.model_probes.resolve_destination", lambda *_: "1.1.1.1")
    is_local = protocol == "ollama_embedding"
    base = (
        "http://127.0.0.1:9" if is_local else "https://generativelanguage.googleapis.com"
        if protocol == "gemini_embedding" else "https://course-model.invalid"
    )
    config = MaterialProbeConfiguration(
        base_url=base, protocol=protocol, operation="embedding", model=name, dimensions=2,
        timeout=10, local_endpoint=is_local, api_key="" if is_local else "example-course-key",
    )
    rows = [
        {"index": 1, "embedding": [0, 1]}, {"index": 0, "embedding": [1, 0]},
    ]
    vectors = [[1, 0], [0, 1]]
    inputs = []

    def handle(request):
        assert request.url.path == endpoint
        if auth:
            assert request.headers[auth].endswith("example-course-key")
        else:
            assert "authorization" not in request.headers
        wire = json.loads(request.content)
        inputs.append(wire)
        response = {
            "gemini_embedding": {"embeddings": [{"values": vector} for vector in vectors]},
            "cohere_v2": {"embeddings": {"float": vectors}},
            "ollama_embedding": {"embeddings": vectors},
            "dashscope": {"output": {"embeddings": rows}},
        }.get(protocol, {"data": rows})
        return httpx.Response(200, json=response)

    transport = httpx.MockTransport(handle)
    model = MaterialModelGateway(config, transport)
    wire, policy = model.request(texts=["first", "second"], text_type="query")
    receipt = model.send(model.endpoint, wire, policy=policy)
    assert model.result(receipt.body, wire) == vectors
    probe = MaterialProbeGateway(config, transport)
    fixed, policy = probe.probe()
    receipt = probe.send(probe.endpoint, fixed, policy=policy)
    assert probe.validate(receipt.body) == {"embedding_dimensions": 2, "input_count": 2}
    if protocol == "gemini_embedding":
        assert inputs[0]["requests"][0]["content"]["parts"][0]["text"].endswith("query: first")
        assert inputs[1]["requests"][0]["content"]["parts"][0]["text"].startswith("title: none |")
    elif protocol in {"cohere_v2", "nvidia_embedding"}:
        assert inputs[0]["input_type"] in {"search_query", "query"}
        assert inputs[1]["input_type"] in {"search_document", "passage"}
    elif protocol == "jina_embedding":
        assert inputs[0]["task"] == "retrieval.query"
        assert inputs[1]["task"] == "retrieval.passage"


def test_ocr_uses_native_image_input_and_validates_provider_text():
    def handle(request):
        wire = json.loads(request.content)
        assert wire["stream"] is False
        image = wire["messages"][0]["content"][0]
        assert image["type"] == "image" and image["source"]["media_type"] == "image/png"
        return httpx.Response(200, json={"stop_reason": "end_turn", "content": [
            {"type": "text", "text": "LEORNIAN 123\n"},
        ]})

    config = MaterialProbeConfiguration(
        base_url="http://127.0.0.1:9", protocol="anthropic", operation="ocr",
        model="fixture-vision", dimensions=2, timeout=10, local_endpoint=True, api_key="ocr-test",
    )
    gateway = MaterialModelGateway(config, httpx.MockTransport(handle))
    probe, policy = gateway.probe()
    assert gateway.validate(gateway.send(gateway.endpoint, probe, policy=policy).body)[
        "fixed_text_recognition"
    ] == "verified"
    wire, policy = gateway.request(image=b"test-image")
    assert gateway.result(gateway.send(gateway.endpoint, wire, policy=policy).body, wire).strip()


@pytest.mark.integration
@pytest.mark.parametrize("rotate_before_tool_result", [False, True])
def test_saved_byok_teaches_via_responses_without_deeptutor(
    database, session, setup_tutor, rotate_before_tool_result,
):
    _, _, conversation = setup_tutor
    received = []
    reasoning = {"type": "reasoning", "id": "rs_course", "encrypted_content": "course-state"}
    tool = {
        "type": "function_call", "id": "fc_course", "call_id": "call_course",
        "name": "learning_get_context", "arguments": "{}",
    }

    class Endpoint(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            return

        def do_POST(self):
            wire = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append((self.path, self.headers["Authorization"], wire))
            if len(received) == 1 and rotate_before_tool_result:
                models.patch_connection(session.token, connection.id, ModelConnectionPatch(
                    expected_revision=connection.revision, api_key="rotated-course-only-key",
                ))
            response = (responses_result(output=[reasoning, tool]) if len(received) == 1 else
                        responses_result("Start with one file and inspect its path."))
            body = ("data: " + json.dumps({"type": "response.completed", "response": response})
                    + "\n\n").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", 0), Endpoint) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base_url = f"http://127.0.0.1:{server.server_port}/v1"
            settings = Settings(
                database_url=database.url, model_configuration_mode="user",
                delivery_enabled=False, workspace_home="", model_api_key="not-a-fallback",
            )
            models = ModelConfigurationWorkflow(database, settings)
            connection = models.create_connection(
                session.token, str(uuid4()), ModelConnectionInput(
                    label="Local Responses endpoint", protocol="openai_responses",
                    base_url=base_url,
                    region="custom", enabled=True, local_endpoint=True, api_key="course-only-key",
                ),
            )
            with pytest.raises(BusinessError, match="does not support"):
                models.save_profile(
                    session.token, str(uuid4()), ModelProfileInput(
                        label="Invalid embeddings", connection_id=connection.id,
                        model="fixture",
                        operation="embedding", roles=["embedding"],
                    ),
                )
            models.save_profile(
                session.token, str(uuid4()), ModelProfileInput(
                    label="Tutor", connection_id=connection.id, model="fixture",
                    operation="chat", roles=["tutor.v1"], enabled=True, allow_private_material=True,
                    context_tokens=65536, max_output_tokens=8192,
                ),
            )
            tutor = TutorWorkflow(database, settings)
            task = tutor.submit(
                session.token, conversation.id, str(uuid4()), TurnInput(text="Where do I start?"),
            )
            loop = AgentLoop(tutor, ChatCompletionsGateway(settings))
            loop.run(task.run_id)
            loop.run(task.run_id)
            run = tutor.get(session.token, task.run_id)
            if rotate_before_tool_result:
                assert run.error_code == "model_unavailable"
            else:
                assert run.status == "succeeded"
        finally:
            server.shutdown()
            thread.join(timeout=3)

    count = 1 if rotate_before_tool_result else 2
    assert len(received) == count
    assert all(path == "/v1/responses" and auth == "Bearer course-only-key"
               for path, auth, _ in received)
    if not rotate_before_tool_result:
        assert reasoning in received[1][2]["input"] and tool in received[1][2]["input"]
        assert received[1][2]["input"][-1]["call_id"] == "call_course"
    with database.transaction(snapshot=True) as db:
        calls = db.execute(
            "SELECT request, status, context_manifest FROM runtime.external_calls "
            "WHERE run_id=%s ORDER BY step", (task.run_id,),
        ).fetchall()
    assert [call["status"] for call in calls] == ["result_recorded"] * count
    for call in calls:
        assert call["request"]["_wire_protocol"] == "openai_responses.v1"
        assert call["context_manifest"]["model_binding"]["connection_id"] == str(connection.id)
    assert "course-only-key" not in json.dumps(calls)
