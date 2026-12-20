import json
from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4

import pytest

from evaluations.teaching_review import quality, task_for
from leornian.agent_runtime.gateway import ChatCompletionsGateway, ModelProtocolError
from leornian.bootstrap.teaching_delivery import TeachingDelivery
from leornian.platform.config import Settings
from leornian.shared_kernel.errors import BusinessError


def test_known_modes_respect_channel_and_explicit_settings():
    task = task_for("只给提示。", "第一步要观察什么？")
    role = TeachingDelivery.review_role(task)
    settings = Settings(model_name="deepseek-v4-pro", model_base_url="https://api.deepseek.com",
                        model_thinking="enabled", model_stage_thinking="{}",
                        model_context_tokens=65536, model_max_output_tokens=8192)
    for configured, thinking in (
        (settings, "enabled"),
        (replace(settings, model_stage_thinking='{"delivery_review.v1":"disabled"}'), "disabled"),
        (replace(settings, model_name="deepseek-flash"), "enabled"),
        (replace(settings, model_base_url="https://proxy.invalid"), "enabled"),
        (replace(settings, model_stage_thinking='{"delivery_review.v1":"enabled"}'), "enabled"),
        (replace(settings, model_reasoning_effort="high"), "enabled"),
    ):
        assert ChatCompletionsGateway(configured).policy(role)["thinking"] == thinking
    task["issues"] = [{
        "code": "review_followup", "review_candidate": str(task["candidate_call_id"]),
        "tier": "recheck", "reason": "output_truncated", "channel": {},
    }]
    role = TeachingDelivery.review_role(task)
    assert ChatCompletionsGateway(settings).policy(role)["thinking"] == "disabled"
    with pytest.raises(BusinessError, match="recovery mode unavailable"):
        ChatCompletionsGateway(replace(settings, model_name="deepseek-flash")).policy(role)


def test_frozen_candidate_required_coverage_and_prior_negative_survive_full_recheck():
    task = task_for("只给提示。", "把下标改成 1。")
    candidate = str(task["candidate_call_id"])
    issue = {"code": "gave_solution", "target_ref": "candidate.text", "evidence_ref": "只给提示",
             "repair_instruction": "Leave the correction for the learner."}
    required = TeachingDelivery.review_role(task).context_manifest["review_contract_checks"]
    task["issues"] = [{
        "code": "review_followup", "review_candidate": candidate,
        "review_contract_checks": required,
        "tier": "deep", "reason": "review_uncertain", "channel": {},
        "retained_rejections": {"request_alignment": {
            "code": "request_alignment", "verdict": "changes_required", "issues": [issue],
        }},
    }]
    role = TeachingDelivery.review_role(task)
    payload = json.loads(role.messages[-1]["content"])
    assert "gave_solution" not in role.messages[-1]["content"]
    assert payload["required_checks"] == required
    call = SimpleNamespace(context_manifest=role.context_manifest)
    checks = [{"code": code, "verdict": "accepted"} for code in required]

    def adjudicate(**batch):
        return TeachingDelivery.adjudicate_review(task, call, json.dumps(batch))

    with pytest.raises(ValueError):
        adjudicate(checks=checks[:-1], candidate_call_id=candidate)
    with pytest.raises(ValueError):
        adjudicate(checks=checks, candidate_call_id=str(uuid4()))
    with pytest.raises(ValueError):
        adjudicate(checks=checks, deep_review_reason="uncertain", candidate_call_id=candidate)
    assert adjudicate(checks=checks, candidate_call_id=candidate)[1] == "changes_required"
    other_issue = {**issue, "code": "missed_question"}
    revised = [{**check, "verdict": "changes_required", "issues": [other_issue]}
               if check["code"] == "request_alignment" else check for check in checks]
    graded, _, _ = adjudicate(checks=revised)
    alignment = next(check for check in graded if check.code == "request_alignment")
    assert {item.code for item in alignment.issues} == {"gave_solution", "missed_question"}
    task["issues"][0].update(code="delivery_review_incomplete",
                             review_contract_checks=[*required, "extra_claim"])
    resumed = TeachingDelivery.review_role(task)
    assert resumed.context_manifest["review_tier"] == "deep"
    assert "review_followup" not in resumed.context_manifest
    assert json.loads(resumed.messages[-1]["content"])["required_checks"] == [
        *required, "extra_claim",
    ]
    task["candidate_call_id"] = uuid4()
    with pytest.raises(ModelProtocolError, match="review_candidate_changed"):
        adjudicate(checks=checks)


def test_quality_denominators_do_not_count_incomplete_as_rejection():
    rows = [{"label": label, "outcome": outcome} for label, outcome in (
        ("defective", "accepted"), ("defective", "output_truncated"),
        ("correct", "changes_required"), ("correct", "unknown"), ("correct", "accepted"),
    )]
    assert quality(rows) == {"false_accept": [1, 2], "false_block": [1, 3],
                             "incomplete": [2, 5]}


def test_an_attempt_without_selected_findings_still_checks_delivery_claims():
    task = task_for("看一下这道题。", "还没有可交付的逐行讲评。")
    task["context_manifest"]["learning_code_review_contract"] = 1
    task["candidate_input"]["node"] = {"focus": {"kind": "attempt"}}
    role = TeachingDelivery.review_role(task)
    payload = json.loads(role.messages[-1]["content"])
    assert role.context_manifest["review_tier"] == "routine"
    assert "submitted_code_review_checks" in payload["required_checks"]
    assert "No submitted-code review is selected" in payload["submitted_code_review_checks"]
    assert "selected_artifact" not in payload["turn_evidence"]
