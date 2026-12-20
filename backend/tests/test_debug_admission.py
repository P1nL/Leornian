import json
from uuid import uuid4

import pytest
from pydantic import ValidationError

from leornian.modules.tutor.debug_admission import (
    ConservativeScopeChoice,
    DebugAdmissionEvidence,
    admit,
    needs_admission,
)

BOUNDS_ID, VALUE_ID = str(uuid4()), str(uuid4())
ORIGINAL = "`label = 'ok'; print(label[2])` 报 IndexError。"
GLOBAL = {"mode": "example", "basis": "stated", "turn_ids": [str(uuid4())]}
PREFERENCES = {
    "default": GLOBAL,
    "conditions": [
        {"id": BOUNDS_ID, "text": "这类越界问题", "default": {
            "mode": "hint", "basis": "inferred", "turn_ids": [str(uuid4()), str(uuid4())],
            "condition_id": BOUNDS_ID,
        }},
        {"id": VALUE_ID, "text": "取值后运算的问题", "default": {
            "mode": "example", "basis": "inferred", "turn_ids": [str(uuid4()), str(uuid4())],
            "condition_id": VALUE_ID,
        }},
    ],
}
PREVIOUS = {
    "debug_help": {"mode": "hint"},
    "debug_problem": {
        "turn_id": str(uuid4()), "condition_id": BOUNDS_ID,
        "learner_message": {"text": ORIGINAL, "truncated": False},
    },
}


def preference(text, mode="hint", *, applicability="recurring_scope", condition=None,
               offered=False):
    return {
        "applicability": applicability, "mode": mode, "quote": text,
        "condition_quote": condition, "offered": offered,
    }


def primary(relation="new", *, quote=None, request=None, evidence=None, condition=None,
            setting=None):
    return ConservativeScopeChoice.model_validate_json(json.dumps({
        "surface": "conversation", "debug_context": {"relation": relation, "quote": quote},
        "debug_help": {"fallback": "hint"}, "help_request": request,
        "matched_condition_id": condition, "debug_default_change": setting,
        "preference_evidence": evidence,
    }), strict=True)


def checked(text, *, relation="new", evidence=None, condition=None, match=None, equivalents=None):
    return DebugAdmissionEvidence.model_validate_json(json.dumps({
        "relation": relation, "relation_quote": text, "matched_condition_id": condition,
        "match_quote": match, "preference_evidence": evidence, "reason": "只核对所给原话。",
        "equivalent_condition_quotes": equivalents,
    }), strict=True)


def test_one_off_request_is_answered_but_does_not_become_memory():
    text = "这次直接演示，用改好的 Python 代码让我看一下。"
    proposal = primary("continue", request={"mode": "example", "quote": text},
                       evidence=preference(text, "example"))
    review = checked(
        text, relation="continue", condition=BOUNDS_ID, match=ORIGINAL,
        evidence=preference(text, "example", applicability="current_only"),
    )
    result = admit(proposal, review, PREFERENCES, PREVIOUS, [text])

    assert not result.memory_allowed and not result.default_allowed
    assert result.choice.help_request.mode == "example"
    active = result.choice.with_context(PREVIOUS, [text])
    scope, _ = active.resolve(
        messages=[text], debugging_default=None, anchor_available=False,
        surfaces=["conversation", "quiet"],
    )
    assert scope.debug_help.mode == "example" and scope.debug_help.source == "request"
    assert "preference_applicability_unconfirmed" in result.receipt["reasons"]


def test_even_agreeing_excerpts_cannot_drop_the_current_messages_limit():
    text = "这次直接演示，之后我还是自己排查。"
    clipped = "直接演示"
    evidence = preference(clipped, "example")
    proposal = primary(request={"mode": "example", "quote": clipped}, evidence=evidence)
    result = admit(proposal, checked(text, evidence=evidence), PREFERENCES, {}, [text])

    assert not result.memory_allowed
    assert result.choice.help_request.quote == clipped
    assert "preference_message_incomplete" in result.receipt["reasons"]


def test_agreeing_recurring_scope_can_create_a_condition():
    text = "这类越界问题，指出先核对哪一处就够了，剩下我想自己排。"
    condition = "这类越界问题"
    evidence = preference(text, condition=condition)
    proposal = primary(
        request={"mode": "hint", "quote": "指出先核对哪一处就够了", "condition_quote": condition},
        evidence=evidence,
    )
    result = admit(proposal, checked(text, evidence=evidence), PREFERENCES, {}, [text])

    assert result.memory_allowed and not result.default_allowed
    assert result.choice.matched_condition_id is None
    assert result.choice.help_request.condition_quote == condition


def test_recurring_scope_reuses_only_an_independently_matched_condition():
    text = "遇到这种越界，先给我一个核对方向，余下我自己排。"
    phrase = "这种越界"
    evidence = preference(text, condition=phrase)
    proposal = primary(
        condition=BOUNDS_ID, evidence=evidence,
        request={"mode": "hint", "quote": "先给我一个核对方向", "condition_quote": phrase},
    )
    result = admit(
        proposal, checked(text, evidence=evidence, condition=BOUNDS_ID, match=phrase),
        PREFERENCES, {}, [text],
    )

    assert result.memory_allowed and result.receipt["condition_confirmed"]
    assert str(result.choice.matched_condition_id) == BOUNDS_ID


@pytest.mark.parametrize("missing_from", ["request", "primary", "checker"])
def test_omitted_condition_never_downgrades_a_scoped_request_to_global(missing_from):
    text = "这类越界问题只给方向。"
    phrase = "这类越界问题"
    first = preference(text, condition=None if missing_from == "primary" else phrase)
    second = preference(text, condition=None if missing_from == "checker" else phrase)
    proposal = primary(
        request={"mode": "hint", "quote": "只给方向",
                 "condition_quote": None if missing_from == "request" else phrase},
        evidence=first,
    )
    result = admit(proposal, checked(text, evidence=second), PREFERENCES, {}, [text])

    assert not result.memory_allowed
    assert "preference_scope_disagreement" in result.receipt["reasons"]


@pytest.mark.parametrize(("text", "phrase", "observed", "allowed"), [
    ("今后，排错时，只给提示。", "今后，排错时", "排错时，", True),
    ("以后遇到越界问题，只给提示。", "越界问题", "以后遇到越界问题", False),
    ("以后排错时，只给提示。", "排错时", "今后排错时", False),
    ("下课以后排错时只给提示。", "排错时", "以后排错时", False),
    ("以后只在字符串越界时给提示。", "越界时", "以后只在字符串越界时", False),
    ("以后非考试时只给提示。", "考试时", "非考试时", False),
    ("以后排错时只给提示。", "排错时", None, False),
])
def test_future_condition_allows_only_attested_boundary_variations(
    text, phrase, observed, allowed,
):
    proposal = primary(
        "none", setting={"mode": "hint", "quote": text, "condition_quote": phrase},
        evidence=preference(text, applicability="explicit_future", condition=phrase),
    )
    review = checked(text, relation="unknown", evidence=preference(
        text, applicability="explicit_future", condition=observed,
    ))
    result = admit(proposal, review, PREFERENCES, {}, [text])
    assert result.memory_allowed is allowed
    assert ("preference_scope_disagreement" in result.receipt["reasons"]) is not allowed
    if allowed:
        assert result.choice.debug_default_change.condition_quote == phrase


@pytest.mark.parametrize(("text", "first", "second", "mode", "future"), [
    ("遇到列表越界，也就是索引超出列表范围时，先给线索。",
     "列表越界", "索引超出列表范围时", "hint", False),
    ("凡是函数没有显式返回值的情况，默认举例说明。",
     "函数没有显式返回值", "凡是函数没有显式返回值的情况", "example", True),
    ("For parsing failures (invalid input syntax), let me try on my own from now on.",
     "invalid input syntax", "parsing failures", "wait", True),
])
def test_independently_equivalent_original_spans_need_no_shared_words(
    text, first, second, mode, future,
):
    kind = "explicit_future" if future else "recurring_scope"
    proposed = {"mode": mode, "quote": text, "condition_quote": first}
    proposal = primary(
        "new", quote=text, setting=proposed if future else None,
        request=None if future else proposed,
        evidence=preference(text, mode, applicability=kind, condition=first),
    )
    evidence = preference(text, mode, applicability=kind, condition=second)
    review = checked(text, evidence=evidence, equivalents=[first])
    result = admit(proposal, review, PREFERENCES, {}, [text])
    assert result.memory_allowed and not result.default_allowed
    assert result.receipt["checked"]["equivalent_condition_quotes"] == [first]
    retained = result.choice.debug_default_change if future else result.choice.help_request
    assert retained.condition_quote == first
    refused = admit(proposal, checked(text, evidence=evidence, equivalents=[]),
                    PREFERENCES, {}, [text])
    assert not refused.memory_allowed


@pytest.mark.parametrize("future", [True, False])
def test_both_observers_restore_the_full_scope_instead_of_saving_a_broader_fragment(future):
    text = "只在练习课遇到字符串越界时给线索，考试时不要。"
    agreed = "只在练习课遇到字符串越界时"
    proposed = {"mode": "hint", "quote": text, "condition_quote": "越界时"}
    evidence = preference(
        text, applicability="explicit_future" if future else "recurring_scope", condition=agreed,
    )
    choice = primary("new", quote=text, evidence=evidence,
                     setting=proposed if future else None, request=None if future else proposed)
    review = checked(text, evidence=evidence, equivalents=[])
    result = admit(choice, review, PREFERENCES, {}, [text])
    assert result.memory_allowed
    accepted = result.choice.debug_default_change if future else result.choice.help_request
    assert accepted.condition_quote == agreed
    assert (choice.debug_default_change or choice.help_request).condition_quote == "越界时"


@pytest.mark.parametrize(("phrase", "first", "second", "alternatives", "mode"), [
    ("输入错误", "输入错误", "解析失败", ["输入错误"], "hint"),
    ("语法错误", "其他问题", "解析失败", ["语法错误"], "hint"),
    ("语法错误", "语法错误", None, ["语法错误"], "hint"),
    ("语法错误", "语法错误", "解析失败", ["语法错误"], "clear"),
    ("语法错误", "语法错误", "解析失败", ["其他问题"], "hint"),
])
def test_scope_alternatives_cannot_replace_grounding_or_change_reset_scope(
    phrase, first, second, alternatives, mode,
):
    text = "语法错误（解析失败）时给提示，其他问题不要。"
    proposal = primary(
        "none", setting={"mode": mode, "quote": text, "condition_quote": phrase},
        evidence=preference(text, mode, applicability="explicit_future", condition=first),
    )
    review = checked(
        text, relation="unknown", equivalents=alternatives,
        evidence=preference(text, mode, applicability="explicit_future", condition=second),
    )
    result = admit(proposal, review, PREFERENCES, {}, [text])
    assert not result.memory_allowed
    assert "preference_scope_disagreement" in result.receipt["reasons"]


@pytest.mark.parametrize("case", ["one_off", "old_condition", "inferred"])
def test_future_wording_cannot_replace_independent_agreement_or_problem_evidence(case):
    text = "以后排错时默认给提示，这次也一样。"
    setting = {"mode": "hint", "quote": text, "condition_quote": "排错时"}
    kind = "recurring_scope" if case == "inferred" else "explicit_future"
    proposal = primary(
        "continue", quote=text, request=setting, setting=None if case == "inferred" else setting,
        evidence=preference(text, applicability=kind, condition="排错时"),
        condition=BOUNDS_ID if case == "old_condition" else None,
    )
    review = checked(
        text, relation="continue",
        evidence=preference(text, applicability="current_only" if case == "one_off" else kind,
                            condition="排错时" if case == "inferred" else "以后排错时"),
        condition=BOUNDS_ID if case == "old_condition" else None, match=text,
    )
    result = admit(proposal, review, PREFERENCES, {}, [text])
    assert not result.memory_allowed and not result.default_allowed
    assert not result.choice.debug_default_change and not result.choice.matched_condition_id
    assert result.choice.debug_context.relation == "unknown"


@pytest.mark.parametrize("duplicate", [True, False])
def test_new_or_continuing_problem_does_not_decide_an_explicit_future_setting(duplicate):
    text = "以后排错时默认给提示，这次也一样。"
    evidence = preference(text, applicability="explicit_future", condition="排错时")
    setting = {"mode": "hint", "quote": text, "condition_quote": "排错时"}
    proposal = primary(
        "continue", quote=text, request=setting, setting=setting if duplicate else None,
        evidence=evidence,
    )
    result = admit(proposal, checked(text, relation="new", evidence=evidence),
                   PREFERENCES, PREVIOUS, [text])
    assert result.memory_allowed and not result.default_allowed
    assert result.choice.debug_context.relation == "unknown"
    assert not result.choice.matched_condition_id
    assert result.choice.debug_default_change.condition_quote == "排错时"
    assert result.choice.help_request.mode == "hint"


def test_explicit_future_and_current_help_have_separate_modes_and_provenance():
    text = "这次请演示，以后默认只给我线索。"
    evidence = preference(text, applicability="explicit_future")
    proposal = primary(
        "new", quote=text, request={"mode": "example", "quote": "这次请演示"},
        evidence=evidence,
    )
    result = admit(proposal, checked(text, evidence=evidence), PREFERENCES, {}, [text])
    assert result.memory_allowed and not result.default_allowed
    active = result.choice.with_context({}, [text])
    scope, memory = active.resolve(
        messages=[text], debugging_default=None, anchor_available=False,
        surfaces=["conversation", "quiet"],
    )
    assert scope.debug_help.source == "request" and scope.debug_help.mode == "example"
    assert memory.source == "standing" and memory.mode == "hint" and memory.quote == text


@pytest.mark.parametrize("match", ["这类越界问题", ORIGINAL])
def test_explicit_update_of_a_known_condition_needs_current_evidence(match):
    text = "以后这类越界问题给我看一个例子。"
    evidence = preference(text, "example", applicability="explicit_future",
                          condition="这类越界问题")
    proposal = primary("continue", quote=text, condition=BOUNDS_ID, evidence=evidence)
    review = checked(text, relation="new", condition=BOUNDS_ID, match=match, evidence=evidence)
    result = admit(proposal, review, PREFERENCES, PREVIOUS, [text])
    assert result.choice.debug_context.relation == "unknown" and not result.default_allowed
    if match == ORIGINAL:
        assert not result.memory_allowed and not result.choice.matched_condition_id
    else:
        assert result.memory_allowed and str(result.choice.matched_condition_id) == BOUNDS_ID
        assert result.choice.debug_default_change.mode == "example"


@pytest.mark.parametrize("case", ["different_scope", "extra_limit", "offered", "clear",
                                  "different_mode", "one_off", "missing_check", "too_long"])
def test_missing_setting_never_promotes_unverified_or_conflicting_preferences(case):
    text = "以后排错时，仅在课上，给提示。考试时不要。"
    if case == "too_long":
        text += "还有很多背景。" * 40
    mode = "clear" if case == "clear" else "hint"
    evidence = preference(text, mode, applicability="explicit_future", condition="以后排错时")
    proposal = primary(
        "new", quote="以后排错时", evidence=evidence,
        request={"mode": "hint", "quote": "给提示", "condition_quote": "以后排错时"},
    )
    other = {**evidence, **{
        "different_scope": {"condition_quote": "考试时"},
        "extra_limit": {"condition_quote": "以后排错时，仅在课上，给提示"},
        "offered": {"offered": True},
        "different_mode": {"mode": "example"},
        "one_off": {"applicability": "current_only"},
    }.get(case, {})}
    review = None if case == "missing_check" else checked(text, evidence=other, equivalents=[])
    result = admit(proposal, review, PREFERENCES, {}, [text])
    assert not result.memory_allowed and not result.default_allowed
    assert not result.choice.debug_default_change and result.choice.help_request.mode == "hint"


@pytest.mark.parametrize("offered", [None, True])
def test_uncertain_or_offered_choices_do_not_enter_memory(offered):
    text = "这类越界问题只给方向。"
    evidence = preference(text, condition="这类越界问题", offered=offered)
    proposal = primary(
        request={"mode": "hint", "quote": "只给方向", "condition_quote": "这类越界问题"},
        evidence=evidence,
    )
    result = admit(proposal, checked(text, evidence=evidence), PREFERENCES, {}, [text])
    assert not result.memory_allowed


def test_matching_evidence_must_describe_the_actual_current_request_mode():
    text = "这类问题给示例。"
    evidence = preference(text, "hint", condition="这类问题")
    proposal = primary(
        request={"mode": "example", "quote": "给示例", "condition_quote": "这类问题"},
        evidence=evidence,
    )
    result = admit(proposal, checked(text, evidence=evidence), PREFERENCES, {}, [text])
    assert not result.memory_allowed
    assert result.choice.help_request.mode == "example"


def test_new_program_disagreement_does_not_inherit_the_old_problem_or_global_default():
    text = "`price = {'A': '7'}; amount = price['A'] + 3` 报 TypeError。"
    proposal = primary("continue", condition=BOUNDS_ID)
    review = checked(text, relation="new", condition=VALUE_ID, match=text)
    result = admit(proposal, review, PREFERENCES, PREVIOUS, [text])

    assert result.choice.debug_context.relation == "unknown"
    assert result.choice.matched_condition_id is None
    assert result.choice.debug_help.fallback == "hint"
    assert not result.default_allowed and not result.memory_allowed


def test_old_values_quote_is_rejected_for_current_price_without_an_admission_call():
    text = "`price = {'A': '7'}; amount = price['A'] + 3` 报 TypeError，键明明存在，问题在哪里？"
    old = "另一个例子：`values = [10, 20]; print(values[2])` 也报 IndexError"
    empty = {"default": None, "conditions": []}
    previous = {
        "debug_help": {"mode": "hint"},
        "learner_message": {"text": old, "truncated": False},
        "debug_problem": {"learner_message": {"text": old, "truncated": False}},
    }
    proposal = primary("new", quote=old)
    assert not needs_admission(proposal, empty, previous)

    result = admit(proposal, None, empty, previous, [text])

    assert result.choice.debug_context.relation == "unknown"
    assert result.choice.debug_context.quote is None
    assert result.choice.debug_help.fallback == "hint"
    assert result.choice.matched_condition_id is None
    assert not result.memory_allowed and not result.default_allowed
    assert result.receipt["primary"]["relation_quote"] == old
    assert "relation_quote_not_current" in result.receipt["reasons"]


@pytest.mark.parametrize(
    "relation", ["new", "continue", "resolved", "topic_change", "none", "unknown"],
)
def test_foreign_relation_quote_rejects_memory_and_condition_but_keeps_current_help(relation):
    text = "以后取值后运算的问题都给我一个示例。"
    phrase = "取值后运算的问题"
    evidence = preference(text, "example", applicability="explicit_future", condition=phrase)
    proposal = primary(
        relation, quote=ORIGINAL, condition=VALUE_ID, evidence=evidence,
        request={"mode": "example", "quote": "给我一个示例", "condition_quote": phrase},
        setting={"mode": "example", "quote": text, "condition_quote": phrase},
    )
    review = checked(
        text, relation="closed" if relation in {"resolved", "topic_change"} else
        relation if relation in {"new", "continue"} else "unknown",
        condition=VALUE_ID, match=phrase, evidence=evidence,
    )
    result = admit(proposal, review, PREFERENCES, PREVIOUS, [text])

    assert result.choice.debug_context.relation == "unknown"
    assert result.choice.debug_context.quote is None
    assert result.choice.matched_condition_id is None
    assert result.choice.debug_default_change is None
    assert not result.memory_allowed and not result.default_allowed
    assert not result.receipt["relation_confirmed"]
    assert not result.receipt["condition_confirmed"]
    assert "relation_quote_not_current" in result.receipt["reasons"]
    active = result.choice.with_context(PREVIOUS, [text])
    scope, _ = active.resolve(
        messages=[text], debugging_default=None, anchor_available=False,
        surfaces=["conversation", "quiet"],
    )
    assert scope.debug_help.mode == "example" and scope.debug_help.source == "request"


def test_foreign_continuation_quote_cannot_inherit_previous_condition_or_apply_default():
    text = "继续"
    result = admit(
        primary("continue", quote=ORIGINAL),
        checked(text, relation="continue", condition=BOUNDS_ID, match=ORIGINAL),
        PREFERENCES, PREVIOUS, [text],
    )
    assert result.choice.debug_context.relation == "unknown"
    assert result.choice.matched_condition_id is None
    assert not result.default_allowed


def test_condition_disagreement_cannot_fall_back_to_an_available_global_default():
    text = "这里仍然报错。"
    result = admit(
        primary("continue", condition=BOUNDS_ID),
        checked(text, relation="continue", condition=VALUE_ID, match=text),
        PREFERENCES, PREVIOUS, [text],
    )

    assert result.receipt["relation_confirmed"]
    assert result.choice.matched_condition_id is None
    assert not result.default_allowed


def test_short_followup_requires_both_same_problem_and_same_condition():
    text = "继续"
    proposal = primary("continue")
    review = checked(text, relation="continue", condition=BOUNDS_ID, match=ORIGINAL)
    result = admit(proposal, review, PREFERENCES, PREVIOUS, [text])

    assert result.default_allowed and str(result.choice.matched_condition_id) == BOUNDS_ID
    assert result.choice.debug_context.relation == "continue"
    missing_match = admit(
        proposal, checked(text, relation="continue"), PREFERENCES, PREVIOUS, [text],
    )
    assert not missing_match.default_allowed
    assert missing_match.choice.matched_condition_id is None


def test_new_problem_match_cannot_be_supported_only_by_the_old_program():
    text = "另外这段代码也出了问题。"
    result = admit(
        primary("new", condition=BOUNDS_ID),
        checked(text, condition=BOUNDS_ID, match=ORIGINAL),
        PREFERENCES, PREVIOUS, [text],
    )
    assert result.receipt["relation_confirmed"]
    assert not result.default_allowed


def test_untruncated_original_problem_can_support_confirmed_continuity_only():
    text = "接着说"
    previous = {
        **PREVIOUS, "debug_problem": {
            **PREVIOUS["debug_problem"],
            "learner_message": {"text": ORIGINAL, "truncated": True},
        },
    }
    result = admit(
        primary("continue"),
        checked(text, relation="continue", condition=BOUNDS_ID, match=ORIGINAL),
        PREFERENCES, previous, [text],
    )
    assert not result.default_allowed


def test_unknown_or_invalid_review_abstains_without_removing_current_help():
    text = "给我一个示例。"
    proposal = primary("continue", request={"mode": "example", "quote": text})
    with pytest.raises(ValidationError):
        DebugAdmissionEvidence.model_validate({"relation": "continue"})
    result = admit(proposal, None, PREFERENCES, PREVIOUS, [text])

    assert not result.memory_allowed and not result.default_allowed
    assert result.choice.debug_context.relation == "unknown"
    assert result.choice.help_request.mode == "example"
    ordinary = primary("new", request={"mode": "example", "quote": text})
    unreviewed = admit(ordinary, None, {"default": None, "conditions": []}, {}, [text])
    assert unreviewed.choice.debug_context.relation == "new"
    assert not needs_admission(ordinary, {"default": None, "conditions": []}, {})


@pytest.mark.parametrize("condition", [None, "这类越界问题"])
def test_verified_clear_preserves_its_exact_scope(condition):
    text = "以后别固定调试帮法了。" if condition is None else "以后这类越界问题别固定帮法了。"
    evidence = preference(text, "clear", applicability="explicit_future", condition=condition)
    condition_id = BOUNDS_ID if condition else None
    proposal = primary(
        "none", evidence=evidence, condition=condition_id,
        setting={"mode": "clear", "quote": text, "condition_quote": condition},
    )
    review = checked(text, relation="unknown", evidence=evidence,
                     condition=condition_id, match=condition)
    result = admit(proposal, review, PREFERENCES, {}, [text])

    assert result.memory_allowed and not result.default_allowed
    assert result.choice.debug_default_change.mode == "clear"
    assert result.choice.debug_default_change.condition_quote == condition
    assert needs_admission(proposal, PREFERENCES, {})


def test_unverified_future_setting_is_not_carried_as_a_confirmed_change():
    text = "以后调试先演示。"
    proposal = primary(
        "none", setting={"mode": "example", "quote": text},
        evidence=preference(text, "example", applicability="explicit_future"),
    )
    result = admit(proposal, None, PREFERENCES, {}, [text])
    assert not result.memory_allowed
    assert result.choice.debug_default_change is None


def test_admission_is_requested_only_for_positive_memory_or_historical_use():
    empty = {"default": None, "conditions": []}
    assert not needs_admission(primary(), empty, {})
    assert needs_admission(primary(), PREFERENCES, {})
    assert needs_admission(primary("continue"), empty, PREVIOUS)
    assert needs_admission(primary(condition=BOUNDS_ID), empty, {})
    current = primary(request={"mode": "hint", "quote": "先指一下"})
    assert not needs_admission(current, PREFERENCES, {})


def test_focused_admission_only_omits_an_impossible_continuation_without_other_evidence():
    empty = {"default": None, "conditions": []}
    choice = primary("continue", quote=ORIGINAL)
    assert needs_admission(choice, empty, {})
    assert not needs_admission(choice, empty, {}, focused=True)
    result = admit(choice, None, empty, {}, [ORIGINAL])
    assert result.choice.debug_context.relation == "unknown"
    assert not result.memory_allowed and not result.default_allowed
    assert needs_admission(choice, empty, PREVIOUS, focused=True)
    assert needs_admission(choice, PREFERENCES, {}, focused=True)
    for proposal in (
        primary("continue", evidence=preference(ORIGINAL, "hint", applicability="explicit_future")),
        primary("continue", evidence=preference(ORIGINAL, "hint")),
        primary("continue", condition=BOUNDS_ID),
        primary("continue", setting={"mode": "clear", "quote": "以后不设默认"}),
    ):
        assert needs_admission(proposal, empty, {}, focused=True)


def test_oversized_preference_quote_abstains_instead_of_truncating_evidence():
    text = "甲" * 4001
    proposal = primary(
        request={"mode": "hint", "quote": "甲"},
        evidence=preference(text),
    )
    assert proposal.preference_evidence is None
    assert proposal.help_request.mode == "hint"
