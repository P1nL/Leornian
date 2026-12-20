import asyncio
import logging
import time
from contextlib import asynccontextmanager
from uuid import uuid4

from leornian.platform.diagnostics import configure_logging, elapsed_ms, event, log_context


@asynccontextmanager
async def api_lifespan(_app):
    configure_logging("api")
    yield


class RequestDiagnostics:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started, request_id = time.monotonic(), str(uuid4())
        scope.setdefault("state", {})["request_id"] = request_id
        status = None
        method = scope["method"]
        if method not in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}:
            method = "OTHER"

        async def send_with_id(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message = {**message, "headers": [
                    *message.get("headers", ()), (b"x-request-id", request_id.encode("ascii")),
                ]}
            await send(message)

        with log_context(request_id=request_id):
            failure = None
            try:
                await self.app(scope, receive, send_with_id)
            except (Exception, asyncio.CancelledError) as error:
                failure = type(error).__name__
                raise
            finally:
                # Raw paths, queries, request headers and bodies can contain private inputs.
                route = getattr(scope.get("route"), "path", "<unmatched>")
                level = logging.INFO
                if failure or (status and status >= 500):
                    level = logging.ERROR
                elif status and status >= 400:
                    level = logging.WARNING
                elif route == "/health/ready":
                    level = logging.DEBUG
                # If a stream already started, report the status the client actually saw.
                actual = status or (500 if failure and failure != "CancelledError" else None)
                event("http.finished", level=level, method=method, route=route,
                      http_status=actual, duration_ms=elapsed_ms(started), exception_type=failure)


def accepted_turn(result):
    event("tutor.turn_accepted", run_id=result.run_id, turn_id=result.turn_id,
          delivery_id=result.delivery_task_id)
    return result
