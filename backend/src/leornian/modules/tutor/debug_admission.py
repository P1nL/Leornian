"""Admit persistent debugging evidence only after an independent agreeing observation."""

from dataclasses import dataclass
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, ValidationError, field_validator

from leornian.modules.tutor.interaction_contracts import (
    ContextualScopeChoice,
    DebugDefaultChange,
    FinishIntent,
    ScopeChoiceError,
)
from leornian.shared_kernel.contracts import Contract

EvidenceQuote = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000),
]


class PreferenceEvidence(Contract):
    applicability: Literal["current_only", "recurring_scope", "explicit_future", "unclear"]
    mode: Literal["hint", "example", "wait", "clear"]
    quote: EvidenceQuote = Field(
        description="Copy the complete current learner message, including scope and limits.",
    )
    condition_quote: EvidenceQuote | None = None
    offered: bool | None = Field(
        default=None, description="Whether the learner is selecting a manner the Tutor offered.",
    )


class ConservativeScopeChoice(ContextualScopeChoice):
    preference_evidence: PreferenceEvidence | None = None

    @field_validator("preference_evidence", mode="wrap")
    @classmethod
    def valid_evidence_or_none(cls, value, handler):
        try:
            return handler(value)
        except ValidationError:
            return None


class PacedScopeChoice(ConservativeScopeChoice):
    finish_intent: FinishIntent

    def check_finish(self, messages):
        if self.finish_intent == "finish_requested":
            if not messages or not self.wrap_up_request or self.wrap_up_request not in messages[-1]:
                raise ScopeChoiceError(
                    "wrap_up_request",
                    "For finish_requested copy the exact request to end now from the last "
                    "learner message. Otherwise change finish_intent and omit wrap_up_request.",
                )
        elif self.wrap_up_request:
            raise ScopeChoiceError(
                "wrap_up_request", "Omit wrap_up_request for continue or uncertain.",
            )
        if self.finish_intent == "uncertain" and (
            self.surface not in {"quiet", "conversation"} or self.practice_choice
            or self.debug_default_change
        ):
            raise ScopeChoiceError(
                "finish_intent",
                "For uncertain use quiet or conversation and ask whether to end now. "
                "Omit practice_choice and debug_default_change.",
            )


class ActivityScopeChoice(PacedScopeChoice):
    activity_kind: Literal["template", "demo", "choice", "practice"] | None = Field(
        default=None, exclude_if=lambda value: value is None,
        description=(
            "Only for surface=activity. Use template for an ungraded editor or preview, "
            "demo for playback with a completion record, choice for one published single-choice "
            "question with ordinary submission and feedback, practice for other published "
            "questions or custom layouts. "
            "Omit for other or mixed activities. This only selects the initial tool list."
        ),
    )


class DebugAdmissionEvidence(Contract):
    relation: Literal["continue", "new", "closed", "unknown"] = "unknown"
    relation_quote: EvidenceQuote | None = None
    matched_condition_id: UUID | None = None
    match_quote: EvidenceQuote | None = None
    preference_evidence: PreferenceEvidence | None = None
    equivalent_condition_quotes: list[EvidenceQuote] | None = Field(
        default=None, max_length=3, exclude_if=lambda value: value is None,
    )
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]

    @field_validator("preference_evidence", mode="wrap")
    @classmethod
    def valid_evidence_or_none(cls, value, handler):
        try:
            return handler(value)
        except ValidationError:
            return None


@dataclass(frozen=True)
class DebugAdmissionResult:
    choice: ConservativeScopeChoice
    memory_allowed: bool
    default_allowed: bool
    receipt: dict


def needs_admission(choice, preferences, previous, *, focused=False):
    evidence = choice.preference_evidence
    if evidence and evidence.applicability in {"recurring_scope", "explicit_future"}:
        return True
    if choice.debug_default_change or choice.matched_condition_id:
        return True
    if choice.debug_context.relation == "continue" and (not focused or previous.get("debug_help")):
        return True
    active = choice.debug_help is not None or choice.debug_context.relation in {"new", "continue"}
    defaults = [preferences.get("default"), *(
        item.get("default") for item in preferences.get("conditions", [])
    )]
    return active and choice.help_request is None and any(defaults)


def _current_quote(quote, messages):
    return bool(quote) and any(quote in message for message in messages)


def _whole_message(quote, messages):
    return any(quote == message.strip() for message in messages)


def _condition_and_instruction(scopes, request, mode, edges):
    if not request or request.mode != mode or not request.condition_quote or len(scopes) != 2:
        return False
    condition, instruction = sorted(scopes, key=len)
    help_text = request.quote.strip(edges)
    if not help_text or request.condition_quote.strip(edges) != condition:
        return False
    if not instruction.startswith(condition) or not instruction.endswith(help_text):
        return False
    between = instruction[len(condition):-len(help_text)]
    if not between or between[0] not in edges:
        return False
    return between.strip(edges).casefold() in {
        "", "请", "默认", "请默认", "please", "by default", "please default to",
    }


def _confirmed_proposal(proposed, primary, checked, request):
    secondary = checked.preference_evidence
    quotes = (proposed.condition_quote, primary.condition_quote, secondary.condition_quote)
    if not any(quotes):
        return proposed
    if not all(quote and quote in primary.quote for quote in quotes):
        return None
    if proposed.mode == "clear":
        return proposed if len(set(quotes)) == 1 else None
    edges = " \t\r\n，,。；;：:"
    scopes = {quote.strip(edges) for quote in quotes}
    if "" in scopes:
        return None
    if len(scopes) == 1:
        return proposed
    if checked.equivalent_condition_quotes is not None:
        confirmed = {secondary.condition_quote.strip(edges)}
        confirmed.update(
            quote.strip(edges) for quote in checked.equivalent_condition_quotes
            if quote in primary.quote
        )
        if scopes <= confirmed:
            return proposed
    elif _legacy_condition_match(scopes, primary, edges):
        return proposed
    if (primary.applicability == "explicit_future" and request
            and request.quote in primary.quote
            and request.condition_quote in quotes
            and _condition_and_instruction(scopes, request, proposed.mode, edges)):
        return proposed.model_copy(update={"condition_quote": request.condition_quote})
    agreed = primary.condition_quote
    if (agreed == secondary.condition_quote and proposed.condition_quote in agreed
            and agreed in proposed.quote):
        return proposed.model_copy(update={"condition_quote": agreed})
    return None


def _legacy_condition_match(scopes, primary, edges):
    if primary.applicability != "explicit_future" or len(scopes) != 2:
        return False
    shorter, longer = sorted(scopes, key=len)
    if not longer.endswith(shorter):
        return False
    prefix = longer.removesuffix(shorter).rstrip(edges)
    before = primary.quote.partition(longer)[0]
    return prefix in {"以后", "今后", "往后", "从今以后", "从现在起"} and (
        not before or before[-1] in edges + "！？!?"
    )


def _confirmed_preference(choice, checked, messages, relation_confirmed, condition_agreed, reasons):
    primary = choice.preference_evidence
    secondary = checked.preference_evidence if checked else None
    setting, request = choice.debug_default_change, choice.help_request
    if not primary or not secondary:
        if setting or request or primary:
            reasons.append("preference_evidence_missing")
        return None
    future = primary.applicability == "explicit_future"
    if (primary.applicability != secondary.applicability
            or not future and (setting or primary.applicability != "recurring_scope")):
        reasons.append("preference_applicability_unconfirmed")
        return None
    proposed = setting if future else request
    if primary.mode != secondary.mode or proposed and primary.mode != proposed.mode:
        reasons.append("preference_mode_disagreement")
        return None
    if (
        primary.quote != secondary.quote or not _whole_message(primary.quote, messages)
        or proposed and proposed.quote not in primary.quote
    ):
        reasons.append("preference_message_incomplete")
        return None
    if primary.offered is not False or secondary.offered is not False:
        reasons.append("independent_choice_unconfirmed")
        return None
    if future and not proposed:
        if primary.mode == "clear" or (
            isinstance(choice, PacedScopeChoice) and choice.finish_intent == "uncertain"
        ):
            reasons.append("preference_change_unconfirmed")
            return None
        try:
            proposed = DebugDefaultChange(
                mode=primary.mode, quote=primary.quote, condition_quote=primary.condition_quote,
            )
        except ValidationError:
            reasons.append("preference_quote_too_long")
            return None
    if not future and (not request or not relation_confirmed):
        reasons.append("preference_problem_unconfirmed")
        return None
    confirmed = _confirmed_proposal(proposed, primary, checked, request)
    if confirmed is None:
        reasons.append("preference_scope_disagreement")
        return None
    if proposed.condition_quote and not condition_agreed:
        reasons.append("preference_condition_unconfirmed")
        return None
    return confirmed


def admit(choice, evidence, preferences, previous, messages, *, allow_wrap_up=False):
    """Keep current help while declining unconfirmed memory, continuity and defaults."""
    reasons = []
    relation = choice.debug_context.relation
    relation_quote = choice.debug_context.quote
    foreign_quote = relation_quote is not None and not _current_quote(relation_quote, messages)
    expected = "closed" if relation in {"resolved", "topic_change"} else relation
    relation_confirmed = bool(
        not foreign_quote and evidence and expected in {"continue", "new", "closed"}
        and evidence.relation == expected
        and _current_quote(evidence.relation_quote, messages)
        and (relation != "continue" or previous.get("debug_help"))
    )
    retained_relation = relation
    if foreign_quote:
        retained_relation = "unknown"
        reasons.append("relation_quote_not_current")
    elif (
        allow_wrap_up and isinstance(choice, PacedScopeChoice)
        and choice.finish_intent == "finish_requested" and choice.wrap_up_request
        and messages and choice.wrap_up_request in messages[-1]
        and previous.get("debug_help") and relation == "none"
        and choice.surface in {"conversation", "quiet"}
        and not (choice.debug_help or choice.help_request or choice.debug_default_change
                 or choice.matched_condition_id or choice.preference_evidence
                 or choice.practice_choice)
    ):
        retained_relation = "unknown"
        reasons.append("finish_without_debug_transition")
    elif relation == "continue" and not relation_confirmed:
        retained_relation = "unknown"
        reasons.append("continued_problem_unconfirmed")
    elif relation == "new" and evidence and not relation_confirmed:
        retained_relation = "unknown"
        reasons.append("new_problem_unconfirmed")

    future = bool(
        choice.debug_default_change or choice.preference_evidence
        and choice.preference_evidence.applicability == "explicit_future"
    )
    narrowed = future or bool(choice.help_request and choice.help_request.condition_quote)
    selected = str(choice.matched_condition_id) if choice.matched_condition_id else None
    problem = previous.get("debug_problem") or {}
    if not selected and relation == "continue" and relation_confirmed and not narrowed:
        selected = problem.get("condition_id")
    checked_id = (
        str(evidence.matched_condition_id) if evidence and evidence.matched_condition_id else None
    )
    known = next((item for item in preferences.get("conditions", []) if item["id"] == selected),
                 None)
    match_sources = list(messages)
    if not future and relation == "continue" and relation_confirmed:
        original = problem.get("learner_message") or {}
        if not original.get("truncated") and original.get("text"):
            match_sources.append(original["text"])
    condition_confirmed = bool(
        selected and known and checked_id == selected and evidence
        and _current_quote(evidence.match_quote, match_sources)
    )
    if relation in {"continue", "new"} and not relation_confirmed:
        condition_confirmed = bool(
            condition_confirmed and future and choice.preference_evidence
            and known["text"] == choice.preference_evidence.condition_quote
        )
    if foreign_quote:
        condition_confirmed = False
    if (selected or checked_id) and not condition_confirmed:
        reasons.append("condition_match_unconfirmed")
    condition_agreed = condition_confirmed or (
        evidence is not None and selected is None and checked_id is None
    )

    confirmed = None if foreign_quote else _confirmed_preference(
        choice, evidence, messages, relation_confirmed, condition_agreed, reasons,
    )
    memory_allowed = confirmed is not None
    selected_default = preferences.get("default")
    if condition_confirmed:
        selected_default = next(
            item["default"] for item in preferences["conditions"] if item["id"] == selected
        )
    default_allowed = bool(
        relation_confirmed and relation in {"continue", "new"} and condition_agreed
        and choice.help_request is None and not future
        and selected_default is not None
    )
    filtered = choice.model_copy(update={
        "debug_context": choice.debug_context.model_copy(update={
            "relation": retained_relation,
            **({"quote": None} if retained_relation == "unknown" else {}),
        }),
        "matched_condition_id": UUID(selected) if condition_confirmed else None,
        "debug_default_change": confirmed if future else None,
        "help_request": confirmed if memory_allowed and not future else choice.help_request,
    })
    receipt = {
        "version": 1,
        "primary": {
            "relation": relation,
            "relation_quote": relation_quote,
            "matched_condition_id": (
                str(choice.matched_condition_id) if choice.matched_condition_id else None
            ),
            "preference_evidence": (
                choice.preference_evidence.model_dump(mode="json")
                if choice.preference_evidence else None
            ),
        },
        "checked": evidence.model_dump(mode="json") if evidence else None,
        "relation_confirmed": relation_confirmed,
        "condition_confirmed": condition_confirmed,
        "memory_allowed": memory_allowed,
        "default_allowed": default_allowed,
        "reasons": reasons,
    }
    return DebugAdmissionResult(filtered, memory_allowed, default_allowed, receipt)
