import io
import json
import logging
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from leornian.agent_runtime.call_diagnostics import Exchange, call_context
from leornian.agent_runtime.contracts import RoleSpec, StoredCall, TurnAccepted
from leornian.agent_runtime.gateway import ChatCompletionsGateway, DeliveryUnknown
from leornian.entrypoints.api import create_app
from leornian.entrypoints.http_diagnostics import accepted_turn
from leornian.platform.config import Settings
from leornian.platform.diagnostics import JsonLog


@pytest.fixture
def log_lines():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonLog("test"))
    logger = logging.getLogger("leornian")
    original = logger.level
    logger.setLevel(logging.DEBUG)
    logger.addHandler(handler)
    try:
        yield lambda: [json.loads(line) for line in stream.getvalue().splitlines()]
    finally:
        logger.removeHandler(handler)
        logger.setLevel(original)


@pytest.mark.parametrize("deadline", [True, False])
def test_truncated_http_body_keeps_status_and_wire_phase_without_logging_content(
    log_lines, deadline,
):
    partial = b"private learner response"
    sent = []

    class Truncated(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["content-length"]))
            sent.append(True)
            self.send_response(200)
            self.send_header("Content-Length", str(len(partial) + 10))
            self.send_header("X-Request-ID", "untrusted-provider-header")
            self.end_headers()
            self.wfile.write(partial)

        def log_message(self, *_args):
            pass

    with HTTPServer(("127.0.0.1", 0), Truncated) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        try:
            settings = Settings(model_enabled=True, model_local_endpoint=True,
                                model_network_guard=True, model_name="diagnostic-test",
                                model_base_url=f"http://127.0.0.1:{server.server_port}",
                                model_api_key="private-api-key")
            gateway = ChatCompletionsGateway(settings)
            run_id, call_id = uuid4(), uuid4()
            wire = {"model": settings.model_name, "messages": [{"content": "private prompt"}]}
            call = StoredCall(id=call_id, step=2, endpoint=gateway.endpoint, request=wire,
                              response_body=None, http_status=None, applied=False,
                              status="dispatching", policy_snapshot={"stage": "tutor.v1"})
            policy = {"timeout_seconds": 3, "connect_timeout_seconds": 1, "response_bytes": 256}
            with call_context(call, run_id=run_id), pytest.raises(DeliveryUnknown):
                gateway.send(gateway.endpoint, wire, policy=policy if deadline else None)
        finally:
            server.shutdown()
            thread.join()

    logs = log_lines()
    assert sent == [True]
    assert any(row.get("phase") == "tcp_connect" for row in logs)
    assert not any(row["event"] == "external_call.response" for row in logs)
    unknown, = [row for row in logs if row["event"] == "external_call.unknown"]
    assert (unknown["run_id"], unknown["call_id"], unknown["phase"], unknown["reason"]) == (
        str(run_id), str(call_id), "read_body", "RemoteProtocolError",
    )
    assert unknown["http_status"] == 200 and unknown["received_bytes"] == len(partial)
    assert 0 <= unknown["headers_ms"] <= unknown["first_body_ms"] <= unknown["duration_ms"]
    assert not any(secret in str(logs) for secret in (
        "private learner response", "private-api-key", "private prompt",
        "untrusted-provider-header",
    ))


@pytest.mark.parametrize("protocol", ["openai_responses", "chat_completions"])
def test_stream_interruption_records_only_known_protocol_stages(log_lines, protocol):
    def chunks():
        if protocol == "openai_responses":
            yield b'data: {"type":"response.output_text.delta","delta":"private learner"}\n\n'
            yield b'data: {"type":"private event name"}\n\n'
            yield b'data: {"type":"response.completed","response":'
        else:
            yield b'data: {"choices":[{"finish_reason":"stop","delta":{"content":"private"}}]}\n\n'
            yield b'data: {"choices":[],"usage":{"prompt_tokens":4,"private":7}}\n\n'
            yield b'data: [DO'
        raise httpx.RemoteProtocolError("private proxy error")

    settings = Settings(
        model_enabled=True, model_name="test", model_api_key="secret",
        model_base_url="https://example.invalid", model_protocol=protocol,
        model_context_tokens=128000, model_max_output_tokens=4096,
    )
    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(lambda _: httpx.Response(
        200, headers={"content-type": "text/event-stream"}, content=chunks(),
    )))
    messages = [{"role": "user", "content": "private prompt"}]
    request = gateway.request(
        messages, require_tool=False, allowed_tools=(),
        policy=gateway.policy(RoleSpec(messages=messages)),
    )
    with pytest.raises(DeliveryUnknown, match="RemoteProtocolError"):
        gateway.send(gateway.endpoint, request)
    logs = log_lines()
    error, = [row for row in logs if row["event"] == "external_call.unknown"]
    assert error["stream_stage"] == (
        "response.output_text.delta" if protocol == "openai_responses" else "chat_usage"
    )
    assert error["phase"] == "read_body"
    assert 0 <= error["first_body_ms"] <= error["last_body_ms"] <= error["duration_ms"]
    assert "private" not in str(logs) and "secret" not in str(logs)


def test_connect_timeout_has_no_fabricated_http_response(log_lines):
    def timeout(_request):
        raise httpx.ConnectTimeout("secret provider context")

    settings = Settings(model_enabled=True, model_name="test", model_api_key="secret",
                        model_base_url="https://example.invalid")
    gateway = ChatCompletionsGateway(settings, httpx.MockTransport(timeout))
    with pytest.raises(DeliveryUnknown):
        gateway.send(gateway.endpoint, {"model": "test"})
    row = log_lines()[-1]
    assert (row["reason"], row["phase"], row["received_bytes"]) == (
        "ConnectTimeout", "before_headers", 0,
    )
    assert "http_status" not in row and "headers_ms" not in row and "first_body_ms" not in row
    assert "secret provider context" not in str(row)


def test_delayed_listener_connects_before_the_only_model_request(monkeypatch, log_lines):
    sent = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            sent.append(self.rfile.read(int(self.headers["content-length"])))
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *_args):
            pass

    with HTTPServer(("127.0.0.1", 0), Handler, bind_and_activate=False) as server:
        server.server_bind()
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        original = Exchange.trace

        def trace(exchange, name, info):
            original(exchange, name, info)
            if name == "connection.retry.started" and thread.ident is None:
                server.server_activate()
                thread.start()

        monkeypatch.setattr(Exchange, "trace", trace)
        settings = Settings(
            model_enabled=True, model_local_endpoint=True, model_network_guard=True,
            model_base_url=f"http://127.0.0.1:{server.server_port}",
            model_name="test", model_api_key="private-api-key",
        )
        gateway = ChatCompletionsGateway(settings)
        policy = {"timeout_seconds": 10, "connect_timeout_seconds": 3, "response_bytes": 256}
        try:
            response = gateway.send(gateway.endpoint, {"model": "test"}, policy=policy)
        finally:
            if thread.ident is not None:
                server.shutdown()
                thread.join()
    assert response.http_status == 200
    assert len(sent) == 1
    assert [log["phase"] for log in log_lines() if log["event"] == "external_call.reconnect"] == [
        "tcp_connect",
    ]


def test_http_request_can_be_joined_to_run_without_logging_raw_paths_or_errors(log_lines):
    app = create_app()
    accepted = TurnAccepted(run_id=uuid4(), turn_id=uuid4(), delivery_task_id=uuid4())

    @app.post("/probe/{key}")
    def submit(key: str):
        if key == "error":
            raise RuntimeError("private database details")
        return accepted_turn(accepted)

    client = TestClient(app, raise_server_exceptions=False)
    headers = {"Authorization": "Bearer private-credential", "X-Request-ID": "untrusted-id"}
    response = client.post("/probe/private-key?query=private-query", headers=headers,
                           json={"content": "private body"})
    failed = client.post("/probe/error")
    missing = client.get("/unmatched-private-path")
    logs = log_lines()
    request_id = response.headers["x-request-id"]
    assert response.status_code == 200 and UUID(request_id)
    request, = [row for row in logs if row["event"] == "http.finished"
                and row["request_id"] == request_id]
    assert request["route"] == "/probe/{key}" and request["http_status"] == 200
    receipt, = [row for row in logs if row["event"] == "tutor.turn_accepted"]
    assert receipt["request_id"] == request_id and receipt["run_id"] == str(accepted.run_id)
    assert failed.status_code == 500 and missing.status_code == 404
    assert any(r.get("request_id") == failed.headers["x-request-id"]
               and r.get("exception_type") == "RuntimeError" for r in logs)
    assert any(r.get("request_id") == missing.headers["x-request-id"]
               and r.get("route") == "<unmatched>" for r in logs)
    assert not any(private in str(logs) for private in (
        "private-key", "private-query", "private body", "private-credential", "untrusted-id",
        "unmatched-private-path", "private database details",
    ))
