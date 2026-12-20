"""Language transport options shared by the workspace and course gateways."""

import json
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from leornian.platform.model_network import validate_endpoint

_AUTH_HEADERS = {"authorization", "api-key", "x-api-key"}
_RESERVED = {
    "host", "content-length", "content-type", "connection", "transfer-encoding",
    "proxy-authorization", "proxy-connection", "upgrade", "trailer", "te", "expect",
    "cookie", "set-cookie", "accept-encoding", "forwarded", "via",
}


def _header_name(value):
    if (
        not isinstance(value, str)
        or not re.fullmatch(r"[a-zA-Z0-9!#$%&'*+.^_`|~-]{1,128}", value)
        or value.lower() in _RESERVED
        or value.lower().startswith(("x-forwarded-", "x-leornian-"))
    ):
        raise ValueError("Invalid model channel header name.")
    return value


@dataclass(frozen=True)
class LanguageChannel:
    endpoint: str = ""
    auth_mode: str = "auto"
    auth_header: str = ""
    extra_headers: dict[str, str] = field(default_factory=dict, repr=False)

    @classmethod
    def from_profile(cls, profile, connection=None):
        source = connection or profile
        mode = source.get("endpoint_mode") or "base"
        auth = source.get("auth_mode") or "auto"
        if mode not in ("base", "full") or auth not in (
            "auto", "bearer", "x-api-key", "api-key", "custom",
        ):
            raise ValueError("Unsupported model channel configuration.")
        endpoint = ""
        if mode == "full":
            override = (source.get("service_overrides") or {}).get("llm") or {}
            address = override.get("base_url") if override.get("enabled") else None
            endpoint = str(address or source.get("base_url") or "").strip()
            local = urlsplit(endpoint).hostname in {"localhost", "127.0.0.1", "::1"}
            validate_endpoint(endpoint, local)
        name = _header_name(source.get("auth_header")) if auth == "custom" else ""
        headers = profile.get("extra_headers") or {}
        if isinstance(headers, str):
            headers = json.loads(headers)
        if not isinstance(headers, dict):
            raise ValueError("Expected text model channel headers.")
        used = _AUTH_HEADERS | {name.lower()}
        for key, value in headers.items():
            normalized = _header_name(key).lower()
            if (
                normalized in used or not isinstance(value, str)
                or not re.fullmatch(r"[\x20-\x7e]*", value) or value != value.strip()
            ):
                raise ValueError("Invalid or conflicting model channel header.")
            used.add(normalized)
        return cls(endpoint, auth, name, dict(headers))

    def apply(self, headers, secret):
        replaced = {key.lower() for key in self.extra_headers}
        if self.auth_mode != "auto":
            replaced.update(_AUTH_HEADERS)
            replaced.add(self.auth_header.lower())
        for name in list(headers):
            if name.lower() in replaced:
                del headers[name]
        if self.auth_mode != "auto":
            if self.auth_mode == "bearer":
                headers["Authorization"] = f"Bearer {secret}"
            else:
                headers[self.auth_header or self.auth_mode] = secret
        for name, value in self.extra_headers.items():
            headers[name] = value

    def sensitive_values(self):
        # Short switches such as "1" or "on" also occur in ordinary JSON and token counts.
        return tuple(
            value for name, value in self.extra_headers.items()
            if len(value) >= 8 or re.search("key|token|secret|auth|password", name, re.I)
        )

    def revision_fields(self):
        if self.endpoint or self.auth_mode != "auto" or self.extra_headers:
            return [[self.endpoint, self.auth_mode, self.auth_header, self.extra_headers]]
        return []
