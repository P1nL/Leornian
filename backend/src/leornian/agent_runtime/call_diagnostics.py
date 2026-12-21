"""Observe the transport separately from the durable decision about a provider call."""

import logging
import time
from contextlib import contextmanager

import httpx

from leornian.agent_runtime.contracts import ModelCallTiming
from leornian.platform.diagnostics import elapsed_ms, event, log_context


class DeliveryUnknown(Exception):
    """Transport ended without a complete response; the upstream outcome is unknown."""


def call_context(call, *, run_id=None, operation_id=None, stage=None):
    return log_context(
        call_id=call.id, run_id=run_id, operation_id=operation_id, step=call.step,
        stage=call.context_manifest.get("operation") or call.policy_snapshot.get("stage") or stage,
        turn_scope_decision=bool(call.context_manifest.get("deciding_turn_scope")),
    )


_PHASES = {
    "connect_tcp": "tcp_connect", "start_tls": "tls_handshake",
    "send_request_headers": "write_headers", "send_request_body": "write_body",
    "receive_response_headers": "await_headers", "receive_response_body": "read_body",
}


class Exchange:
    def __init__(self):
        self.started = time.monotonic()
        self.phase = "before_headers"
        self.status = self.headers_ms = self.first_body_ms = None
        self.stream_stage = self.last_body_ms = None
        self.received_bytes = 0
        self.model_started = self.chunk_at = time.perf_counter()
        self.first_output = self.last_output = None

    def trace(self, name, _info):
        # httpcore's info may contain headers and stream objects. Only use known phase names.
        if name == "connection.retry.started":
            event("external_call.reconnect", phase=self.phase, duration_ms=elapsed_ms(self.started))
        if name.endswith(".started") and (phase := _PHASES.get(name.split(".")[-2])):
            self.phase = phase
            event("external_call.phase", level=logging.DEBUG, phase=phase,
                  duration_ms=elapsed_ms(self.started))

    async def async_trace(self, name, info):
        self.trace(name, info)

    def headers(self, status):
        self.status, self.headers_ms = status, elapsed_ms(self.started)
        self.phase = "read_body"

    def received(self, chunk):
        if chunk:
            self.chunk_at = time.perf_counter()
            self.last_body_ms = elapsed_ms(self.started)
            if self.first_body_ms is None:
                self.first_body_ms = self.last_body_ms
        self.received_bytes += len(chunk)

    def output_delta(self):
        if self.first_output is None:
            self.first_output = self.chunk_at
        self.last_output = self.chunk_at

    def model_timing(self):
        first, last = self.first_output, self.last_output
        return ModelCallTiming(
            duration_seconds=time.perf_counter() - self.model_started,
            ttft_seconds=first - self.model_started if first is not None else None,
            generation_seconds=last - first if first is not None and last > first else None,
        )

    def measurements(self):
        return dict(phase=self.phase, http_status=self.status, headers_ms=self.headers_ms,
                    first_body_ms=self.first_body_ms, received_bytes=self.received_bytes,
                    stream_stage=self.stream_stage, last_body_ms=self.last_body_ms,
                    duration_ms=elapsed_ms(self.started))


@contextmanager
def observe_exchange(kind, *, timeout, connect_timeout, streaming,
                     http_errors=(httpx.TransportError, httpx.DecodingError)):
    trace = Exchange()
    with log_context(transport=kind, timeout_s=timeout, connect_timeout_s=connect_timeout,
                     streaming=streaming):
        event("external_call.started")
        try:
            yield trace
        except (TimeoutError, *http_errors) as error:
            code = type(error).__name__
            event("external_call.unknown", level=logging.WARNING, reason=code,
                  **trace.measurements())
            raise DeliveryUnknown(code) from None
        except DeliveryUnknown as error:
            # Only these locally authored stream validation codes belong in diagnostics.
            reason = error.args[0] if error.args and error.args[0] in (
                "invalid_completion_stream", "incomplete_completion_stream",
                "response_too_large", "response_deadline_exceeded",
            ) else "transport_unknown"
            event("external_call.unknown", level=logging.WARNING, reason=reason,
                  **trace.measurements())
            raise
        except Exception as error:
            event("external_call.error", level=logging.ERROR, reason=type(error).__name__,
                  **trace.measurements())
            raise
        else:
            level = logging.INFO if trace.status and 200 <= trace.status < 300 else logging.WARNING
            event("external_call.response", level=level, **trace.measurements())
