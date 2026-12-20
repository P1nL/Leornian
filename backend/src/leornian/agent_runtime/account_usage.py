"""Model dispatches owned by one learner, including calls made outside a tutor run."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from leornian.agent_runtime.usage_view import receipt_tokens
from leornian.shared_kernel.contracts import Contract


class UsageCounts(Contract):
    calls: int
    reported_calls: int
    reported_tokens: int | None
    estimated_calls: int
    estimated_tokens: int | None
    missing_usage_calls: int
    unknown_result_calls: int
    pending_calls: int
    input_tokens: int | None
    output_tokens: int | None


class UsageGroup(UsageCounts):
    model: str | None
    task: str


class UsageDay(UsageCounts):
    day: date


class AccountUsage(Contract):
    totals: UsageCounts
    groups: list[UsageGroup]
    days: list[UsageDay]


def _empty():
    return dict.fromkeys(
        (
            "calls",
            "reported_calls",
            "estimated_calls",
            "missing_usage_calls",
            "unknown_result_calls",
            "pending_calls",
        ),
        0,
    ) | dict.fromkeys(("reported_tokens", "estimated_tokens", "input_tokens", "output_tokens"))


def _add(row, tokens, status):
    row["calls"] += 1
    row["unknown_result_calls"] += status == "unknown"
    row["pending_calls"] += status == "dispatching"
    for key in ("input", "output"):
        if key in tokens:
            dest = key + "_tokens"
            row[dest] = (row[dest] or 0) + tokens[key]
    if "total" in tokens:
        row["reported_calls"] += 1
        row["reported_tokens"] = (row["reported_tokens"] or 0) + tokens["total"]
    elif "input" in tokens and "output" in tokens:
        row["estimated_calls"] += 1
        row["estimated_tokens"] = (
            (row["estimated_tokens"] or 0) + tokens["input"] + tokens["output"]
        )
    else:
        row["missing_usage_calls"] += 1


class UsageReport:
    def __init__(self, connection):
        self.connection = connection

    def dispatches(self, actor, start: datetime, end: datetime):
        return self.connection.execute(
            "SELECT c.id, c.dispatched_at, c.usage, c.status, r.input_ref AS turn_id,"
            "r.scope_id AS conversation_id, coalesce(nullif(c.request->>'model',''),"
            "nullif(c.context_manifest->'model_binding'->>'model','')) AS model,"
            "c.context_manifest->'model_binding'->>'protocol' AS provider,"
            "c.context_manifest->'model_binding'->>'workspace_provider_id' "
            "AS workspace_provider_id,"
            "c.context_manifest->'model_binding'->>'workspace_provider_name' "
            "AS workspace_provider_name,"
            "c.policy_snapshot->'token_rates' AS token_rates,"
            "c.context_manifest->'service_usage' AS service_usage,"
            "c.context_manifest->'model_binding'->>'operation' AS service,"
            "c.context_manifest->>'operation' AS operation,"
            "coalesce(c.policy_snapshot->>'stage',c.context_manifest->>'operation',"
            "r.policy_version,'model') AS task FROM runtime.external_calls c "
            "LEFT JOIN runtime.runs r ON r.id=c.run_id "
            "WHERE ((r.actor_id=%s) OR (c.run_id IS NULL AND c.actor_id=%s "
            "AND c.context_manifest ? 'model_binding')) "
            "AND c.dispatched_at>=%s AND c.dispatched_at<%s "
            "AND c.status NOT IN ('not_sent','prepared')",
            (actor.id, actor.id, start, end),
        )

    def year(self, actor, year: int, zone: ZoneInfo):
        start = datetime(year, 1, 1, tzinfo=zone)
        totals, groups, days = _empty(), {}, {}
        for row in self.dispatches(actor, start, start.replace(year=year + 1)):
            tokens = receipt_tokens(row["usage"])
            key = (row["model"], row["task"])
            day = row["dispatched_at"].astimezone(zone).date()
            if key not in groups:
                groups[key] = _empty()
            if day not in days:
                days[day] = _empty()
            for bucket in (totals, groups[key], days[day]):
                _add(bucket, tokens, row["status"])
        return AccountUsage(
            totals=UsageCounts(**totals),
            groups=[
                UsageGroup(model=k[0], task=k[1], **v)
                for k, v in sorted(
                    groups.items(), key=lambda x: (-x[1]["calls"], x[0][0] or "", x[0][1])
                )
            ],
            days=[UsageDay(day=d, **v) for d, v in sorted(days.items())],
        )
