"""Use the workspace's selected search engine from a course worker."""

import hashlib
import hmac
import json
import sqlite3
from contextlib import closing
from functools import partial
from itertools import chain
from pathlib import Path
from types import FunctionType, SimpleNamespace
from urllib.parse import urlsplit

import requests
from pydantic import BaseModel, Field

from leornian.agent_runtime.call_diagnostics import DeliveryUnknown
from leornian.agent_runtime.contracts import Receipt
from leornian.shared_kernel.errors import BusinessError


def digest(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


class Search(BaseModel):
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    query: str = Field(min_length=1, max_length=4000)
    max_results: int = Field(ge=1, le=8)
    include_domains: list[str] = Field(default_factory=list)


def selection(home):
    from deeptutor.multi_user.paths import get_admin_path_service
    from deeptutor.services.config.provider_runtime import (
        get_model_catalog_service,
        resolve_search_runtime_config,
        search_missing_credential,
    )
    from deeptutor.services.search import _get_source_filter_settings, _get_web_search_config

    from leornian.platform.workspace_service_usage import catalog_snapshot

    if not get_admin_path_service().workspace_root.is_relative_to(home.resolve()):
        raise BusinessError("dt_search_unavailable", "无法读取当前工作区的搜索配置。")
    service = get_model_catalog_service()
    catalog = service.load()
    profile = service.get_active_profile(catalog, "search")
    if not profile or profile["id"] != catalog["services"]["search"].get("active_profile_id"):
        return None
    cfg = resolve_search_runtime_config(catalog=catalog, service=service)
    if (
        not profile.get("provider")
        or cfg.provider == "none"
        or cfg.unsupported_provider
        or cfg.provider != cfg.requested_provider
        or search_missing_credential(cfg.provider, cfg.api_key, cfg.base_url)
        or not _get_web_search_config().get("enabled", True)
    ):
        return None
    policy = _get_source_filter_settings()
    # Do not send a course query or candidate to an additional, unjournaled remote checker.
    if policy.get("enabled", True) and any(
        policy.get(f"use_{name}") and policy.get(f"{name}_api_key")
        for name in ("moderation", "web_risk")
    ):
        return None
    identity = [
        profile["id"],
        profile.get("provider_ref"),
        cfg.provider,
        cfg.api_key,
        cfg.base_url,
        cfg.proxy,
        cfg.max_results,
        cfg.search_engine,
        policy,
    ]
    # Keep the original binding identity so a prepared operation retains its configuration.
    key = (home / ".course-bridge-key").read_bytes().strip()
    revision = hmac.digest(key, digest(identity), "sha256").hex()
    return (
        {
            "source": "deeptutor",
            "provider": cfg.provider,
            "profile_id": profile["id"],
            "revision": revision,
        },
        cfg,
        policy,
        catalog_snapshot(catalog, "search", profile),
    )


def search_once(provider, query, options):
    method = provider.search
    function = method.__func__
    if function.__globals__.get("requests") is not requests:
        return method(query, **options)
    # The pinned HTTP adapters import requests directly and discard the HTTP status on errors.
    # Bind a course-only transport to this invocation; concurrent DT chats keep their own client.
    with requests.Session() as session:
        session.trust_env = False

        def send(verb, url, **kwargs):
            reply = session.request(verb, url, allow_redirects=False, **kwargs)
            if reply.status_code != 200:
                # In particular, a 307/308 must never forward a provider key or repeat the POST.
                raise requests.HTTPError("Search provider rejected the request", response=reply)
            return reply

        http = SimpleNamespace(
            get=partial(send, "GET"),
            post=partial(send, "POST"),
            HTTPError=requests.HTTPError,
            exceptions=requests.exceptions,
        )
        call = FunctionType(
            function.__code__,
            {**function.__globals__, "requests": http},
            function.__name__,
            function.__defaults__,
            function.__closure__,
        )
        call.__kwdefaults__ = function.__kwdefaults__
        return call(provider, query, **options)


def run_selected(cfg, policy, request, snapshot):
    from deeptutor.services.search.providers import get_provider
    from deeptutor.services.search.source_filter import filter_web_search_response

    from leornian.platform.workspace_service_usage import service_call

    limit = min(request.max_results, cfg.max_results)
    options = {
        "max_results": limit,
        "timeout": 60,
        "include_answer": False,
        "include_raw_content": False,
        "enrich": False,
    }
    if cfg.base_url:
        options["base_url"] = cfg.base_url
    if cfg.proxy:
        options["proxy"] = cfg.proxy
    if cfg.search_engine:
        options["search_engine"] = cfg.search_engine
    query = request.query
    if request.include_domains:
        if cfg.provider == "tavily":
            options["include_domains"] = request.include_domains
        else:
            domains = " OR ".join(f"site:{domain}" for domain in request.include_domains)
            query += f" ({domains})"
    provider = get_provider(cfg.provider, api_key=cfg.api_key, **options)
    if cfg.provider in {"tavily", "brave", "jina"} and cfg.base_url:
        # These pinned adapters read the endpoint from the instance, not the search kwargs.
        address = urlsplit(cfg.base_url)
        if address.path in {"", "/"}:
            address = address._replace(path=urlsplit(provider.BASE_URL).path)
        provider.BASE_URL = address.geturl().rstrip("/")
    if cfg.provider == "perplexity":
        # The SDK otherwise retries some paid requests inside a single provider.search().
        provider._client = provider.client.with_options(max_retries=0, timeout=60)
    with service_call(snapshot, cfg.provider, cfg.provider, source="mastery"):
        response = search_once(provider, query, options)
    result = filter_web_search_response(response, **policy)
    rows, seen = [], set()
    for hit in chain(result.search_results, result.citations):
        if len(rows) >= limit:
            break
        url = hit.url
        if not url or len(url) > 4096 or url in seen:
            continue
        try:
            parsed = urlsplit(url)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username:
                continue
            if request.include_domains and not any(
                parsed.hostname == domain or parsed.hostname.endswith("." + domain)
                for domain in request.include_domains
            ):
                continue
        except ValueError:
            continue
        title = hit.title[:500]
        if cfg.api_key and (cfg.api_key in url or cfg.api_key in title):
            continue
        seen.add(url)
        rows.append({"url": url, "title": title or url[:500]})
    return {"status": 200, "results": rows}


def receipts(home):
    path = home / "course-search"
    path.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path / "receipts.sqlite")
    db.execute(
        "CREATE TABLE IF NOT EXISTS searches("
        "id TEXT PRIMARY KEY, actor TEXT NOT NULL, request TEXT NOT NULL, receipt TEXT)"
    )
    return db


def search(home, actor, operation, request: Search):
    fingerprint = hashlib.sha256(digest(request.model_dump())).hexdigest()
    with closing(receipts(home)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT actor,request,receipt FROM searches WHERE id=?", (str(operation),)
        ).fetchone()
        if row:
            if (str(actor), fingerprint) != row[:2]:
                raise DeliveryUnknown("dt_search_receipt_mismatch")
            return json.loads(row[2]) if row[2] else None
        selected = selection(home)
        if not selected or selected[0]["revision"] != request.revision:
            receipt = {"status": 409, "reason": "configuration_changed"}
        else:
            receipt = None
        db.execute(
            "INSERT INTO searches VALUES(?,?,?,?)",
            (
                str(operation),
                str(actor),
                fingerprint,
                json.dumps(receipt) if receipt else None,
            ),
        )
    if receipt:
        return receipt
    try:
        receipt = run_selected(selected[1], selected[2], request, selected[3])
    except Exception as exc:  # noqa: BLE001 - DT adapters also raise plain Exception after dispatch.
        # Keep ambiguous failures unknown. Never pass upstream error text or credentials on.
        code = getattr(getattr(exc, "response", None), "status_code", None)
        if not isinstance(code, int) or not 400 <= code < 500:
            return None
        receipt = {"status": code, "reason": "provider_rejected"}
    with closing(receipts(home)) as db, db:
        db.execute(
            "UPDATE searches SET receipt=? WHERE id=?", (json.dumps(receipt), str(operation))
        )
    return receipt


class WorkspaceSearch:
    def __init__(self, home, owner_file, actor):
        self.home, self.owner_file, self.actor = home, owner_file, actor

    def owns_workspace(self):
        try:
            data = json.loads(self.owner_file.read_text(encoding="utf8"))
            return data["actor"] == str(self.actor)
        except FileNotFoundError:
            return False
        except (OSError, ValueError, KeyError, TypeError):
            raise BusinessError("dt_search_unavailable", "无法读取本机工作区学习身份。") from None

    @classmethod
    def for_actor(cls, settings, actor):
        if not settings.workspace_home or not settings.workspace_owner_file:
            return None
        selected = cls(Path(settings.workspace_home), Path(settings.workspace_owner_file), actor.id)
        return selected if selected.owns_workspace() else None

    def binding(self):
        if not self.owns_workspace():
            return None
        selected = selection(self.home)
        return selected[0] if selected else None

    def receipt(self, operation, binding=None, request=None):
        if not self.owns_workspace():
            if request is not None:
                raise DeliveryUnknown("dt_search_receipt_unavailable")
            return None
        if request is None:
            if not (self.home / "course-search" / "receipts.sqlite").is_file():
                return None
            with closing(receipts(self.home)) as db:
                row = db.execute(
                    "SELECT receipt FROM searches WHERE actor=? AND id=?",
                    (str(self.actor), str(operation)),
                ).fetchone()
            result = json.loads(row[0]) if row and row[0] else None
        else:
            try:
                result = search(
                    self.home,
                    self.actor,
                    operation,
                    Search.model_validate({**request, "revision": binding["revision"]}),
                )
            except (OSError, sqlite3.Error, ValueError, BusinessError) as exc:
                raise DeliveryUnknown("dt_search_receipt_unavailable") from exc
            if result is None:
                raise DeliveryUnknown("dt_search_receipt_unavailable")
        if result is None:
            return None
        return Receipt(
            http_status=result["status"],
            body=json.dumps({key: value for key, value in result.items() if key != "status"}),
        )
