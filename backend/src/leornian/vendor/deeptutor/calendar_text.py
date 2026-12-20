# Adapted from HKUDS/DeepTutor 122cd984, deeptutor/services/calendar/ics.py; Apache-2.0.
from __future__ import annotations

_FOLD = 75

def _text(name: str, value: str) -> str:
    return _prop(name, _escape(value))

def _prop(name: str, value: str, **params: str) -> str:
    extra = "".join(f";{key}={raw}" for key, raw in params.items())
    return f"{name}{extra}:{value}"

def _escape(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace("\r", "\\n")
    )

def _fold(line: str) -> str:
    """Fold ``line`` to 75 UTF-8 octets, splitting on character boundaries."""
    data = line.encode("utf-8")
    if len(data) <= _FOLD:
        return line
    chunks: list[bytes] = []
    limit = _FOLD
    rest = data
    while rest:
        if len(rest) <= limit:
            chunks.append(rest)
            break
        n = limit
        while n > 0 and rest[n] & 0xC0 == 0x80:
            n -= 1
        if n == 0:
            n = limit
        chunks.append(rest[:n])
        rest = rest[n:]
        limit = _FOLD - 1
    first, *more = chunks
    return "\r\n".join([first.decode("utf-8"), *[f" {piece.decode('utf-8')}" for piece in more]])
