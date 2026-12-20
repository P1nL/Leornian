"""One resolved budget for context construction, transport and durable replay."""

import json
import math
from typing import Any
from urllib.parse import urlsplit

from leornian.shared_kernel.errors import BusinessError
from leornian.vendor.deeptutor.model_wire import chat_endpoint

DEFAULT_RESPONSE_BYTE_LIMIT = 512_000
VERIFIED_REVIEW_CHANNELS = frozenset({
    ("chat_completions", "https://api.deepseek.com/chat/completions", "deepseek-v4-pro"),
})

STAGES = {
    "tutor.v1": (16384, 300),
    "planner.v1": (16384, 300),
    "lesson.v1": (12000, 600),
    "item_author.v1": (16384, 600),
    "item_blind.v1": (16384, 600),
    "item_review.v1": (8192, 300),
    "gate_relation.v1": (8192, 300),
    "transfer_relation.v1": (8192, 300),
    "evaluation.v1": (6000, 180),
    "delivery_review.v1": (8192, 300),
    "artifact.v1": (12000, 600),
    "material_check.v1": (8192, 300),
    "material_review.v1": (8192, 300),
}


def flash_responses(settings):
    return (settings.model_protocol == "openai_responses"
            and settings.model_name == "deepseek-flash"
            and chat_endpoint(settings.model_protocol, settings.model_base_url)
            == "https://api.deepseek.com/responses")


def routine_course_call(settings, role, *, overrides):
    """Classify calls only for a role explicitly configured for adaptive effort."""
    manifest = role.context_manifest
    if role.policy_version == "planner.v1":
        return manifest.get("planning_aligned_review") and "delivery_review.v1" not in overrides
    if role.policy_version in {"item_author.v1", "item_blind.v1", "item_review.v1"}:
        return (manifest.get("item_prompt_layout") in {"item-prefix.v8", "item-prefix.v9"}
                and manifest.get("item_kind") in {"choice", "response"}
                and not manifest.get("item_redesign"))
    if role.policy_version == "tutor.v1":
        return manifest.get("course_effort") == "routine"
    deepseek = (urlsplit(settings.model_base_url).hostname == "api.deepseek.com"
                and settings.model_name in {"deepseek-flash", "deepseek-v4-pro"})
    if role.policy_version == "material_check.v1":
        return deepseek
    if role.policy_version != "delivery_review.v1":
        return False
    tier = manifest.get("review_tier")
    scope = manifest.get("review_scope")
    return (
        manifest.get("relation_only_review") or manifest.get("route_discussion") == 1
        or tier == "routine" and scope in {"full", "text_impact", "operation_impact"}
        or deepseek and tier is None and scope == "operation_impact"
    )


def estimate_tokens(value: Any) -> int:
    # Deliberately labelled estimate, not a provider tokenizer or a byte/token identity.
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return math.ceil(sum(1.5 if ord(char) > 127 else 0.35 for char in text))


def resolve_policy(settings, role, capability: dict) -> dict:
    window, maximum = capability["context_window"], capability["max_output_tokens"]
    if window <= 0 or maximum <= 0:
        raise BusinessError("model_unavailable", "Register the current channel's token capacity.")
    try:
        overrides = json.loads(settings.model_stage_thinking or "{}")
        if not isinstance(overrides, dict) or any(
            stage not in STAGES or value not in {"enabled", "disabled"}
            for stage, value in overrides.items()
        ):
            raise ValueError("Invalid stage thinking configuration.")
    except (TypeError, ValueError):
        raise BusinessError(
            "model_unavailable", "Stage thinking overrides need known stages and enabled/disabled."
        ) from None
    fallback = (
        overrides.get("tutor.v1", settings.model_thinking or None)
        if role.policy_version == "artifact.v1"
        else settings.model_thinking or None
    )
    thinking = overrides.get(role.policy_version, fallback)
    effort = settings.model_reasoning_effort
    if effort == "adaptive":
        if settings.model_protocol not in {"openai_responses", "chat_completions", "azure_openai"}:
            effort = "default"
        elif (thinking == "enabled" and role.policy_version not in overrides
              and routine_course_call(settings, role, overrides=overrides)):
            effort = "low"
        else:
            effort = ""
    if effort and effort != "default":
        thinking = "disabled" if effort == "none" else "enabled"
    if thinking not in {None, "enabled", "disabled"}:
        raise BusinessError("model_unavailable", "Unsupported thinking configuration.")
    if settings.model_output_budget_multiplier < 1:
        raise BusinessError("model_unavailable", "Output budget multiplier must be positive.")
    tier = (role.context_manifest.get("review_tier")
            if role.policy_version == "delivery_review.v1" else None)
    verified = False
    if tier and role.policy_version not in overrides and not settings.model_reasoning_effort:
        channel = (settings.model_protocol, chat_endpoint(settings.model_protocol,
                   settings.model_base_url), settings.model_name)
        verified = channel in VERIFIED_REVIEW_CHANNELS
        # Only a recorded, incomplete review can enter the one-time recovery path.
        if verified and tier == "recheck" and thinking == "enabled":
            thinking = "disabled"
    if tier == "recheck" and (not verified or thinking != "disabled"):
        raise BusinessError("provider_configuration_changed", "Review recovery mode unavailable.")
    base, timeout = STAGES[role.policy_version]
    if role.context_manifest.get("deciding_turn_scope"):
        base = 1024
    final_target = min(
        base * settings.model_output_budget_multiplier * role.output_multiplier, maximum
    )
    output = maximum if thinking == "enabled" else final_target
    margin = max(256, math.ceil(window * 0.005))
    if final_target + margin >= window:
        raise BusinessError("model_unavailable", "Output reservation cannot fit this channel.")
    policy = {
        "version": "stage-policy.v2",
        "stage": role.policy_version,
        "model": settings.model_name,
        "context_window": window,
        "max_output_tokens": output,
        "model_max_output_tokens": maximum,
        "final_output_target_tokens": final_target,
        "reasoning_token_limit": None,
        "output_budget_kind": "shared_reasoning_and_content"
        if thinking == "enabled"
        else "content",
        "input_limit": min(
            capability.get("max_input_tokens", window), window - final_target - margin
        ),
        "estimate_margin": margin,
        "timeout_seconds": timeout,
        "connect_timeout_seconds": min(timeout, 20),
        "thinking": thinking,
        "response_bytes": max(DEFAULT_RESPONSE_BYTE_LIMIT, output * 32),
        "capability_source": capability.get("source", "operator"),
    }
    if role.context_manifest.get("history_after_first_user") and role.optional_history:
        policy["history_after_first_user"] = True
    if settings.model_token_rates:
        policy["token_rates"] = dict(settings.model_token_rates)
    if role.policy_version == "delivery_review.v1" and (
        scope := role.context_manifest.get("review_scope")
    ) in {"full", "operation_impact", "text_impact"}:
        policy["review_scope"] = scope
    if tier:
        policy.update(review_tier=tier, review_protocol=settings.model_protocol)
        if verified and thinking == "enabled":
            policy["review_recheck_thinking"] = "disabled"
    if effort:
        if effort == "default":
            policy["provider_default_effort"] = True
        elif thinking == "enabled" or settings.model_protocol == "openai_responses":
            policy["reasoning_effort"] = effort
    return policy


def allocate_output(request: dict, policy: dict) -> dict:
    """Resolve NEW requests only; existing prepared request/policy pairs remain immutable."""
    if policy.get("version") != "stage-policy.v2" or policy.get("thinking") != "enabled":
        return request
    input_estimate = math.ceil(estimate_tokens(request) * policy.get("estimator_factor", 1.0))
    available = min(
        policy["model_max_output_tokens"],
        policy["context_window"] - input_estimate - policy["estimate_margin"],
    )
    if available < policy["final_output_target_tokens"]:
        raise BusinessError("precondition_failed", "Required input exceeds the channel budget.")
    policy["max_output_tokens"] = available
    policy["response_bytes"] = max(DEFAULT_RESPONSE_BYTE_LIMIT, available * 32)
    policy["calibrated_input_tokens"] = input_estimate
    return {**request, "max_tokens": available}


def fit_optional_history(request: dict, history: list[list[dict]], policy: dict) -> dict:
    """Keep required input atomic; add complete, recent dialogue pairs if they fit."""
    factor = policy.get("estimator_factor", 1.0)
    if estimate_tokens(request) * factor > policy["input_limit"]:
        raise BusinessError("precondition_failed", "Required input exceeds the channel budget.")
    base = request["messages"]
    anchor = next((i for i, message in enumerate(base) if message["role"] == "user"), len(base))
    if policy.get("history_after_first_user") and anchor < len(base):
        anchor += 1
    selected = []
    for pair in reversed(history):
        proposed = {**request, "messages": base[:anchor] + pair + selected + base[anchor:]}
        if estimate_tokens(proposed) * factor <= policy["input_limit"]:
            selected = pair + selected
    return {**request, "messages": base[:anchor] + selected + base[anchor:]}
