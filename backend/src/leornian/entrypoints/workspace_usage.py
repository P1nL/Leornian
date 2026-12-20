"""Join the local workspace's accounting with its learner's dispatched model calls."""

import asyncio
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from deeptutor.services.llm.metrics import TurnUsage, current_usage
from deeptutor.services.llm.usage_ledger import combined_usage_records
from deeptutor.services.session import get_session_store
from deeptutor.services.session.usage_statistics import aggregate_usage
from deeptutor.services.session.workspace_preferences import (
    WORKSPACE_MODE_READING,
    WORKSPACE_MODES,
    upgrade_workspace_preferences,
)
from deeptutor.services.workspace import get_content_workspace_service
from deeptutor.services.workspace.activity import data_activity
from deeptutor.services.workspace.context import workspace_context
from deeptutor.services.workspace.models import WorkspaceError
from fastapi import Depends, HTTPException, Query
from starlette.responses import JSONResponse

from leornian.agent_runtime.account_usage import UsageReport
from leornian.agent_runtime.usage_view import CourseCostEstimate, receipt_cost, receipt_tokens
from leornian.entrypoints.workspace_media import usage as course_media_usage
from leornian.modules.identity.application import Identity
from leornian.modules.identity.infrastructure import PgIdentityStore
from leornian.platform.service_pricing import service_estimate

UsageScope = Literal["all", "chat", "learning"]
TOKEN_FIELDS = ("total_tokens", "prompt_tokens", "completion_tokens")


def learning_usage(source):
    async def collect():
        token = current_usage.set(TurnUsage(source=source))
        try:
            yield
        finally:
            current_usage.reset(token)

    return Depends(collect)


def _session_scope(value):
    prefs = upgrade_workspace_preferences(value)
    if (
        prefs.get("note_document_id")
        or str(prefs.get("workspace_mode") or "") in WORKSPACE_MODES
        or ("workspace_mode" not in prefs and prefs.get("session_kind") == WORKSPACE_MODE_READING)
    ):
        return "learning"
    return "chat"


async def _native_records(start, end, scope):
    stores = []
    history = []
    with data_activity():
        workspaces = [""] + [
            row["workspace_id"]
            for row in get_content_workspace_service().list_workspaces()
            if row["kind"] == "workspace"
        ]
        for workspace in workspaces:
            try:
                with workspace_context(workspace) as context:
                    history.extend(await get_session_store().usage_records(start, end))
                    stores.append(context)
            except WorkspaceError:
                continue
        records = await asyncio.to_thread(combined_usage_records, history, start, end)
        if scope == "all":
            return records

        uncategorized = {row["session_id"] for row in records if row.get("session_id")}
        categories = {}
        for context in stores:
            with workspace_context(context):
                store = get_session_store()
                remaining = list(uncategorized)
                for offset in range(0, len(remaining), 500):
                    batch = remaining[offset : offset + 500]
                    for session in await store.get_session_summaries(batch):
                        categories[session["session_id"]] = _session_scope(session["preferences"])
                        uncategorized.discard(session["session_id"])

    return [
        row for row in records
        if categories.get(row.get("session_id")) == scope
        or (
            scope == "learning"
            and row.get("session_id") not in categories
            and row.get("source") in {"co_writer", "mastery", "notes", "immersive_reading"}
        )
    ]


def _course_record(row):
    tokens = receipt_tokens(row["usage"])
    snapshot = row.get("service_usage") or {}
    service = snapshot.get("service") or row.get("service") or "llm"
    if service == "chat":
        service = "llm"
    estimated = "total" not in tokens and {"input", "output"} <= tokens.keys()
    if estimated:
        tokens["total"] = tokens["input"] + tokens["output"]
    summary = {
        "provider": row["provider"] or "",
        "model": row["model"] or "",
        "total_calls": 1,
        "estimated_calls": int(estimated),
        **{
            field: tokens[key]
            for field, key in zip(TOKEN_FIELDS, ("total", "input", "output"), strict=True)
            if key in tokens
        },
    }
    if "cached_input" in tokens and tokens["cached_input"] <= tokens.get("input", -1):
        summary.update(
            cache_read_input_tokens=tokens["cached_input"],
            cache_input_tokens=tokens["input"],
            cache_reported_calls=1,
        )
    if "cache_write" in tokens:
        summary["cache_creation_input_tokens"] = tokens["cache_write"]
    cost = receipt_cost(row, tokens)
    quantities = {}
    if service != "llm" and row["status"] == "result_recorded":
        quantities.update(snapshot.get("quantities") or {})
        count = tokens.get("total")
        if service in {"embedding", "rerank"} and count is None:
            count = tokens.get("input")
        if count is not None:
            quantities["tokens"] = count
        rate = snapshot.get("service_rate")
        amount = service_estimate(rate, quantities)
        if amount is not None:
            cost = CourseCostEstimate(currency=rate["currency"], amount=amount)
    return {
        "workspace_provider_id": (
            snapshot.get("workspace_provider_id") or row["workspace_provider_id"] or None
        ),
        "workspace_provider_name": (
            snapshot.get("workspace_provider_name") or row["workspace_provider_name"] or None
        ),
        "service": service, "quantities": quantities,
        "status": row["status"],
        "cost": cost,
        "created_at": row["dispatched_at"].timestamp(),
        "session_id": row["conversation_id"],
        "activity_id": str(row["turn_id"] or row["id"]),
        "summaries": [summary],
    }


def _native_channel_records(native):
    """Use per-call channel snapshots without attributing old calls to today's defaults."""
    known, unattributed = [], []
    for record in native:
        remaining = []
        for summary in record.get("summaries") or ():
            calls = summary.get("call_details") or ()
            if not any(call.get("workspace_provider_id") or call.get("service") for call in calls):
                remaining.append(summary)
                continue
            legacy = TurnUsage()
            for call in calls:
                if not (call.get("workspace_provider_id") or call.get("service")):
                    legacy.calls.append(call)
                    continue
                status = {"completed": "result_recorded", "interrupted": "unknown"}.get(
                    call.get("status"), "failed_known",
                )
                row = _course_record({
                    "id": call["call_id"], "conversation_id": record.get("session_id"),
                    "turn_id": record.get("turn_id"), "status": status, "usage": call,
                    "workspace_provider_id": call.get("workspace_provider_id"),
                    "service_usage": call,
                    "workspace_provider_name": call.get("workspace_provider_name"),
                    "provider": call.get("workspace_protocol"), "model": call.get("model"),
                    "token_rates": None if call.get("estimated") else call.get("token_rates"),
                    "dispatched_at": datetime.fromtimestamp(record["created_at"], ZoneInfo("UTC")),
                })
                if call.get("estimated"):
                    row["summaries"][0]["estimated_calls"] = 1
                known.append(row)
            if legacy.calls:
                remaining.append(legacy.summary())
        if remaining:
            unattributed.append({**record, "summaries": remaining})
    return known, unattributed


def _native_channels(native, models):
    # Aggregated zero writes can also mean that no call reported this field.
    reported_writes = {
        (call.get("provider") or "", call.get("model") or "")
        for record in native
        for summary in record.get("summaries") or []
        for call in summary.get("call_details") or []
        if isinstance(call, dict) and call.get("cache_creation_input_tokens") is not None
    }
    return [
        {
            **model,
            "service": "llm",
            "workspace_provider_id": None,
            "workspace_provider_name": None,
            "protocol": None,
            "estimated_costs": {},
            "unpriced_calls": model["total_calls"],
            "cache_read_input_tokens": (
                model["cache_read_input_tokens"] if model["cache_reported_calls"] else None
            ),
            "cache_creation_input_tokens": (
                model["cache_creation_input_tokens"]
                if model["cache_creation_input_tokens"]
                or (model["provider"], model["model"]) in reported_writes else None
            ),
            "missing_token_calls": None,
            "unknown_result_calls": None,
            "pending_calls": None,
        }
        for model in models
    ]


def _channel_usage(channels, course):
    groups = {}
    names = {}
    costs = Counter()
    priced = 0
    for record in course:
        summary = record["summaries"][0]
        provider_id = record["workspace_provider_id"]
        if provider_id and record["workspace_provider_name"]:
            if provider_id not in names or names[provider_id][0] < record["created_at"]:
                names[provider_id] = record["created_at"], record["workspace_provider_name"]
        service = record["service"]
        key = provider_id, service, summary["provider"], summary["model"]
        if key not in groups:
            groups[key] = {
                "workspace_provider_id": provider_id,
                "service": service, "quantities": Counter(),
                "provider": summary["provider"],
                "protocol": summary["provider"] or None,
                "model": summary["model"],
                "total_calls": 0, "estimated_calls": 0, "cache_reported_calls": 0,
                "cache_input_tokens": 0, "missing_token_calls": 0,
                "unknown_result_calls": 0, "pending_calls": 0,
                "estimated_costs": Counter(), "unpriced_calls": 0,
                **dict.fromkeys((*TOKEN_FIELDS, "cache_read_input_tokens",
                                 "cache_creation_input_tokens")),
            }
        group = groups[key]
        group["quantities"].update(record["quantities"])
        for field in ("total_calls", "estimated_calls", "cache_reported_calls",
                      "cache_input_tokens", *TOKEN_FIELDS, "cache_read_input_tokens",
                      "cache_creation_input_tokens"):
            if field in summary:
                group[field] = (group[field] or 0) + summary[field]
        if service in {"llm", "ocr", "rerank", "embedding"}:
            group["missing_token_calls"] += any(field not in summary for field in TOKEN_FIELDS)
        group["unknown_result_calls"] += record["status"] == "unknown"
        group["pending_calls"] += record["status"] == "dispatching"
        if (cost := record["cost"]) is not None:
            group["estimated_costs"][cost.currency] += cost.amount
            costs[cost.currency] += cost.amount
            priced += 1
        else:
            group["unpriced_calls"] += 1
    for group in groups.values():
        name = names.get(group["workspace_provider_id"])
        group["workspace_provider_name"] = name[1] if name else None
        group["cache_hit_rate"] = (
            group["cache_read_input_tokens"] / group["cache_input_tokens"]
            if group["cache_input_tokens"] else None
        )
        channels.append(group)
    channels.sort(key=lambda group: group["total_tokens"] or 0, reverse=True)
    return channels, costs, priced


def _report(native, course, year, zone):
    report = aggregate_usage(native + course, year=year, timezone=zone.key).model_dump()
    missing = Counter()
    by_model = defaultdict(Counter)
    by_day = Counter()
    incomplete_calls = 0
    for row in course:
        summary = row["summaries"][0]
        fields = [field for field in TOKEN_FIELDS if field not in summary]
        missing.update(fields)
        by_model[summary["provider"], summary["model"]].update(fields)
        if "total_tokens" in fields:
            by_day[datetime.fromtimestamp(row["created_at"], zone).date().isoformat()] += 1
        incomplete_calls += bool(fields)

    def fill_absent(totals, absent):
        for field in TOKEN_FIELDS:
            if totals[field] == 0 and totals["total_calls"] == absent[field]:
                totals[field] = None

    fill_absent(report["totals"], missing)
    for model in report["models"]:
        fill_absent(model, by_model[model["provider"], model["model"]])
    for day in report["days"]:
        if by_day[day["date"]] and day["total_calls"] == by_day[day["date"]]:
            day["tracked_turns"] = 0
    known, unattributed = _native_channel_records(native)
    native_models = report["models"] if not course and not known else []
    if unattributed and (course or known):
        native_report = aggregate_usage(unattributed, year=year, timezone=zone.key)
        native_models = [model.model_dump() for model in native_report.models]
    channels, costs, priced = _channel_usage(
        _native_channels(unattributed, native_models), course + known,
    )
    return {
        **report,
        "missing_token_calls": incomplete_calls,
        "channels": channels,
        "estimated_costs": costs,
        "unpriced_calls": report["totals"]["total_calls"] - priced,
    }


def install_usage(app, settings, database, bearer):
    def course_records(token, start, end, scope):
        with database.transaction(snapshot=True) as connection:
            actor = Identity(PgIdentityStore(connection)).authenticate(token)
            try:
                owner = json.loads(Path(settings.workspace_owner_file).read_text(encoding="utf8"))
            except (OSError, ValueError):
                raise HTTPException(403, "Local workspace owner required.") from None
            if not isinstance(owner, dict) or owner.get("actor") != str(actor.id):
                raise HTTPException(403, "Local workspace owner required.")
            records = [] if scope == "chat" else [
                _course_record(row)
                for row in UsageReport(connection).dispatches(actor, start, end)
                if scope == "all" or not (row["operation"] or "").startswith(
                    ("connection-", "workspace-model-test."),
                )
            ]
        media = (
            None if scope == "chat" else course_media_usage(actor.id, start.year, start.tzinfo.key)
        )
        return records, media

    @app.get("/api/settings/workspace-usage", include_in_schema=False)
    async def workspace_usage(
        token: Annotated[str, Depends(bearer)],
        year: int = Query(..., ge=1970, le=9998),
        timezone: str = Query("UTC", max_length=100),
        scope: UsageScope = "all",
    ):
        try:
            zone = ZoneInfo(timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise HTTPException(400, "Invalid timezone") from None
        start = datetime(year, 1, 1, tzinfo=zone)
        end = start.replace(year=year + 1)
        course, media = await asyncio.to_thread(course_records, token, start, end, scope)
        native = await _native_records(start.timestamp(), end.timestamp(), scope)
        report = await asyncio.to_thread(_report, native, course, year, zone)
        return JSONResponse(
            {**report, "course_media": media}, headers={"Cache-Control": "no-store"}
        )
