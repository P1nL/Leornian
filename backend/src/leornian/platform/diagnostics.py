"""Local operational logs. Callers pass identifiers and measurements, never payloads."""

import logging
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from json import dumps
from pathlib import Path
from traceback import walk_tb

_context = ContextVar[dict | None]("leornian_log_context", default=None)
_events = logging.getLogger("leornian.events")


@contextmanager
def log_context(**fields) -> Iterator[None]:
    token = _context.set({**(_context.get() or {}), **fields})
    try:
        yield
    finally:
        _context.reset(token)


def event(name, *, level=logging.INFO, **fields):
    _events.log(level, name, extra={"event_fields": fields})


def elapsed_ms(started):
    return round((time.monotonic() - started) * 1000)


class JsonLog(logging.Formatter):
    def __init__(self, service):
        super().__init__()
        self.service = service

    def format(self, record):
        data = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname, "service": self.service, "logger": record.name,
            **(_context.get() or {}),
        }
        if record.name == _events.name:
            data.update(event=record.msg, **record.event_fields)
        elif record.name.startswith("leornian."):
            data.update(event="application.log", message=record.getMessage())
        else:
            # Framework messages/args and exception text can contain URLs, SQL or task payloads.
            data.update(event="framework.log", location=f"{record.module}:{record.lineno}")
        if record.exc_info and record.exc_info[0]:
            data["exception_type"] = record.exc_info[0].__name__
            data["stack"] = [
                f"{Path(frame.f_code.co_filename).name}:{lineno}:{frame.f_code.co_name}"
                for frame, lineno in walk_tb(record.exc_info[2])
            ][-12:]
        return dumps({k: v for k, v in data.items() if v is not None}, ensure_ascii=True,
                     separators=(",", ":"), default=str)


def configure_logging(service):
    level = os.getenv("LEORNIAN_LOG_LEVEL", "INFO").upper()
    if level not in {"DEBUG", "INFO", "WARNING", "ERROR"}:
        raise ValueError("LEORNIAN_LOG_LEVEL must be DEBUG, INFO, WARNING or ERROR")
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLog(service))
    framework_level = max(logging.WARNING, logging.getLevelNamesMapping()[level])
    logging.basicConfig(level=framework_level, handlers=[handler], force=True)
    logging.getLogger("leornian").setLevel(level)
    for name in ("uvicorn", "uvicorn.error", "celery", "celery.task"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.setLevel(framework_level)
        logger.propagate = True
    logging.getLogger("uvicorn.access").disabled = True  # API logs route templates itself.
    event("service.started")
