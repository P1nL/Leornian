"""Receipt-derived diagnostics. Public views omit request text, endpoint and provider state."""

import json
import math
import re
from datetime import datetime
from typing import Literal
from uuid import UUID

from leornian.agent_runtime.context_usage import (
    ContextTokenEstimate,
    estimate_context,
    journal_fields,
)
from leornian.agent_runtime.contracts import ModelCallTiming
from leornian.agent_runtime.course_prompt import SNAPSHOT_PREFIX
from leornian.agent_runtime.tools import NODE_WEB_TOOL
from leornian.shared_kernel.contracts import Contract
from leornian.shared_kernel.errors import BusinessError
from leornian.vendor.deeptutor.usage_frame import usage_mapping


class ToolBoundaries(Contract):
    attempts: int = 0
    denied: int = 0
    invalid_arguments: int = 0
    stale_source: int = 0
    unclassified: int = 0


class CourseCostEstimate(Contract):
    currency: str
    amount: float


class CourseCallUsage(Contract):
    call_id: UUID
    run_id: UUID
    turn_id: UUID | None = None
    run_created_at: datetime | None = None
    step: int
    stage: str
    phase: str | None = None
    review_verdict: Literal["accepted", "changes_required", "needs_input"] | None = None
    tool_boundaries: ToolBoundaries | None = None
    status: str
    tokens: dict[str, int]
    timing: ModelCallTiming | None = None
    estimated_total: int | None
    estimated_cost: CourseCostEstimate | None = None


class CallSummary(CourseCallUsage):
    context_characters: dict[str, int]
    context_sections: dict[str, int]
    estimated_context_tokens: ContextTokenEstimate | None = None
    provider_lookup_available: bool = False


def completion_id(value):
    return (
        value
        if isinstance(value, str) and re.fullmatch(r"chatcmpl-[a-zA-Z0-9_-]{1,120}", value)
        else None
    )


def known_completion(row):
    if row.get("endpoint") != "https://api.openai.com/v1/chat/completions" or not row.get(
        "binding"
    ):
        return None
    if row.get("provider_completion_id") is not None:
        return completion_id(row["provider_completion_id"])
    try:
        body = json.loads(row.get("response_body") or "{}")
    except (TypeError, ValueError):
        return None
    if not isinstance(body, dict):
        return None
    return completion_id(body.get("id"))


def receipt_tokens(usage):
    frame = usage_mapping(usage)
    tokens = {}
    for key, names in {
        "input": ("prompt_tokens", "input_tokens", "promptTokenCount", "total_input_tokens"),
        "output": ("completion_tokens", "output_tokens", "candidatesTokenCount",
                   "total_output_tokens"),
        "total": ("total_tokens", "totalTokenCount"),
        "cached_input": ("prompt_cache_hit_tokens", "cache_read_input_tokens", "cached_tokens",
                         "cached_content_token_count", "cachedContentTokenCount",
                         "total_cached_tokens"),
        "cache_write": ("cache_creation_input_tokens", "cache_write_tokens"),
        "reasoning": ("reasoning_tokens",),
        "uncached_input": ("prompt_cache_miss_tokens",),
    }.items():
        for name in names:
            if type(frame.get(name)) is int and frame[name] >= 0:
                tokens[key] = frame[name]
                break
    for key, name, fields in (
        ("cached_input", "cached_tokens", ("prompt_tokens_details", "input_tokens_details")),
        ("cache_write", "cache_write_tokens", ("prompt_tokens_details", "input_tokens_details")),
        ("reasoning", "reasoning_tokens", ("completion_tokens_details", "output_tokens_details")),
    ):
        for field in fields:
            count = usage_mapping(frame.get(field), keys=(name,)).get(name)
            if type(count) is int and count >= 0:
                tokens.setdefault(key, count)
    if ("input_tokens" in frame and "prompt_tokens" not in frame and "input" in tokens
            and ("cache_read_input_tokens" in frame or "cache_creation_input_tokens" in frame)):
        plain = tokens.pop("input")
        tokens.setdefault("uncached_input", plain)
        if {"cache_write", "cached_input"} <= tokens.keys():
            tokens["input"] = plain + tokens["cached_input"] + tokens["cache_write"]
    return tokens


def token_cost(tokens, rates):
    """Price disjoint token categories. Output already includes reasoning."""
    if not {"input", "output"} <= tokens.keys():
        return None
    plain_rate, read_rate, write_rate, output_rate = rates
    if "cached_input" not in tokens and read_rate != plain_rate:
        return None
    if "cache_write" not in tokens and write_rate != plain_rate:
        return None
    read = tokens.get("cached_input", 0)
    write = tokens.get("cache_write", 0)
    plain = tokens["input"] - read - write
    if plain < 0 or tokens.get("uncached_input", plain) not in {plain, plain + write}:
        return None
    cost = (plain * plain_rate + read * read_rate + write * write_rate
            + tokens["output"] * output_rate) / 1_000_000
    return cost if math.isfinite(cost) else None


def receipt_cost(row, tokens):
    rates = row.get("token_rates")
    if rates and row["status"] == "result_recorded":
        amount = token_cost(tokens, (
            rates["input"], rates.get("read", rates["input"]),
            rates.get("write", rates["input"]), rates["output"],
        ))
        if amount is not None:
            return CourseCostEstimate(currency=rates["currency"], amount=amount)
    return None


def call_usage(row):
    tokens = receipt_tokens(row["usage"])
    return CourseCallUsage(
        call_id=row["id"], run_id=row["run_id"], turn_id=row.get("turn_id"),
        run_created_at=row.get("run_created_at"), step=row["step"], stage=row["stage"],
        phase=row.get("phase"),
        status=row["status"], tokens=tokens, timing=row.get("model_timing"),
        estimated_cost=receipt_cost(row, tokens),
        estimated_total=(
            tokens["input"] + tokens["output"]
            if {"input", "output"} <= tokens.keys() and "total" not in tokens else None
        ),
    )


def summary(row, *, breakdown=True):
    lengths, sections = {}, {}
    frames = (row.get("course_journal") or {}).get("frames", 0)

    def serialized(value):
        return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")))

    if row["request"].get("tools"):
        sections["tool_definitions"] = serialized(row["request"]["tools"])
    for index, msg in enumerate(row["request"].get("messages", [])):
        role = msg.get("role", "other")
        content = msg.get("content", "")
        size = (
            len(content)
            if isinstance(content, str)
            else len(json.dumps(content, ensure_ascii=False))
        )
        lengths[role] = lengths.get(role, 0) + size
        if role == "system":
            sections["instructions"] = sections.get("instructions", 0) + size
        if role == "tool":
            sections["tool_results"] = sections.get("tool_results", 0) + size
        prefixes = ("Learning context (data): ", SNAPSHOT_PREFIX)
        if role == "user" and (fields := journal_fields(index, content, frames)) is not None:
            for path, value in fields:
                if not path:
                    facts = value.get("turn", value.get("turn_evidence", value))
                    for key in ("materials", "history", "workspace", "observations"):
                        if key in facts:
                            sections[key] = sections.get(key, 0) + serialized(facts[key])
                else:
                    key = next((key for key in path if key in (
                        "materials", "history", "workspace", "observations",
                    )), None)
                    if key:
                        sections[key] = sections.get(key, 0) + serialized(value)
            continue
        if role != "user" or not isinstance(content, str):
            continue
        if content.startswith(prefixes):
            body = content.split(": ", 1)[1]
        elif row["stage"] == "delivery_review.v1" and index in (1, 2):
            body = content
        else:
            continue
        try:
            obj = json.loads(body)
        except ValueError:
            continue
        if isinstance(obj, dict):
            facts = obj.get("turn_evidence", obj)
            if isinstance(facts, dict):
                for field in ("materials", "history", "workspace", "observations"):
                    if field in facts:
                        sections[field] = sections.get(field, 0) + serialized(facts[field])
    return CallSummary(
        **call_usage(row).model_dump(),
        context_characters=lengths,
        context_sections=sections,
        estimated_context_tokens=(
            estimate_context(row["request"], row["stage"], journal_frames=frames)
            if breakdown else None
        ),
        provider_lookup_available=bool(known_completion(row)),
    )


class CallReceipts:
    def __init__(self, db):
        self.db = db

    def rows(self, actor, call_id=None, conversation_id=None, before=None, *, details=True):
        detail_columns = (
            "c.request,c.endpoint,c.provider_completion_id,c.context_manifest->'model_binding' "
            "AS binding,c.context_manifest->'course_journal' AS course_journal,"
            "CASE WHEN c.endpoint='https://api.openai.com/v1/chat/completions' "
            "AND c.provider_completion_id IS NULL THEN c.response_body END AS response_body,"
        ) if details else ""
        return self.db.execute(
            "SELECT c.id,c.run_id,r.input_ref AS turn_id,r.created_at AS run_created_at,"
            "c.step,c.status,c.usage,c.model_timing,"
            "c.policy_snapshot->'token_rates' AS token_rates,"
            + detail_columns
            + "coalesce(c.policy_snapshot->>'stage',r.policy_version) AS stage,"
            "coalesce(c.context_manifest->>'course_phase',CASE "
            "WHEN c.policy_snapshot->>'stage'='course_checkpoint.v1' THEN 'checkpoint' "
            "WHEN c.context_manifest->>'deciding_turn_scope'='true' THEN 'scope' "
            "WHEN c.context_manifest->>'checking_debug_admission'='true' THEN 'debug_admission' "
            "WHEN c.context_manifest->>'review_format_repair'='true' THEN 'review_format_repair' "
            "END) AS phase "
            "FROM runtime.external_calls c "
            "JOIN runtime.runs r ON r.id=c.run_id WHERE r.actor_id=%s "
            + ("AND c.id=%s " if call_id else "")
            + ("AND r.scope_id=%s " if conversation_id else "")
            + ("AND (c.created_at,c.id)<(SELECT p.created_at,p.id FROM runtime.external_calls p "
               "JOIN runtime.runs pr ON pr.id=p.run_id WHERE p.id=%s AND pr.actor_id=r.actor_id "
               "AND pr.scope_id=r.scope_id) " if before else "")
            + "ORDER BY c.created_at DESC,c.id DESC LIMIT 100",
            (
                actor.id,
                *([call_id] if call_id else []),
                *([conversation_id] if conversation_id else []),
                *([before] if before else []),
            ),
        ).fetchall()

    def tool_boundaries(self, actor, call_ids):
        counts = {}
        for row in self.db.execute(
            "SELECT t.external_call_id AS id,t.outcome,t.result->>'code' AS code,"
            "t.result->>'outcome' AS result,t.result='{}'::jsonb AS purged,t.name,count(*) AS n "
            "FROM runtime.tool_invocations t JOIN runtime.runs r ON r.id=t.run_id "
            "WHERE r.actor_id=%s AND t.external_call_id=ANY(%s) GROUP BY 1,2,3,4,5,6",
            (actor.id, call_ids),
        ):
            item = counts.setdefault(row["id"], {"attempts": 0})
            item["attempts"] += row["n"]
            reason = None
            lookup = row["name"] == NODE_WEB_TOOL
            rejected = row["outcome"] == "rejected"
            if row["purged"] or row["outcome"] == "unknown" or (
                lookup and row["result"] == "not_enabled"
            ):
                reason = "unclassified"
            elif rejected and row["code"] == "unauthorized" or (
                lookup and row["result"] == "not_authorized"
            ):
                reason = "denied"
            elif rejected and (
                row["code"] == "invalid_arguments" or lookup and row["code"] == "invalid_question"
            ):
                reason = "invalid_arguments"
            elif row["outcome"] in {"conflict", "rejected"} and row["code"] in {
                "stale_version", "source_not_current",
            }:
                reason = "stale_source"
            elif row["outcome"] in {"rejected", "conflict", "waiting_dependency"}:
                reason = "unclassified"
            if reason:
                item[reason] = item.get(reason, 0) + row["n"]
        return counts

    def list(self, actor, conversation_id):
        rows = self.rows(actor, conversation_id=conversation_id)
        return [summary(row, breakdown=False) for row in rows]

    def calls(self, actor, conversation_id, before=None):
        return [call_usage(row) for row in self.rows(
            actor, conversation_id=conversation_id, before=before, details=False,
        )]

    def get(self, actor, call_id):
        rows = self.rows(actor, call_id=call_id)
        if not rows:
            raise BusinessError("not_found", "找不到这次调用。")
        return summary(rows[0])
