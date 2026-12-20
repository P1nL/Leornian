from typing import Annotated, Literal, get_args
from uuid import UUID

from pydantic import Field, StringConstraints, ValidationError, field_validator, model_validator
from pydantic.json_schema import SkipJsonSchema

from leornian.modules.tutor.message_blocks import message_blocks
from leornian.shared_kernel.contracts import Contract


class NoInteraction(Contract):
    type: Literal["none"] = "none"


class ComposerInteraction(Contract):
    type: Literal["composer"]


class ArtifactInteraction(Contract):
    type: Literal["artifact"]
    exact_handle: UUID
    intent: Literal["introduce_only"]


LearningInteraction = Annotated[
    NoInteraction | ComposerInteraction | ArtifactInteraction, Field(discriminator="type")
]


class LearningReply(Contract):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    interaction: LearningInteraction

    @field_validator("text")
    @classmethod
    def check_local_content(cls, text):
        if "```leornian-ui" in text:
            message_blocks(text)
        return text


NextSpeaker = Literal["can_continue", "wait_for_reply", "wait_for_action", "wrap_up"]


class PracticeChoice(Contract):
    choice: Literal["defer", "request"]
    quote: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class TeachingPacing(Contract):
    next_step: NextSpeaker
    resume_at: Annotated[str, StringConstraints(strip_whitespace=True, max_length=240)]
    check_topic: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
    ] | None = None
    practice_choice: PracticeChoice | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )


DebugMode = Literal["hint", "example", "wait"]
LearnerQuote = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
]
HELP_SOURCE_CHOICES = (
    "request: the learner independently names how to help, even for a specific problem. "
    "once: the learner expressly limits that way of helping to one occasion or answers "
    "a choice of help the Tutor actually offered. "
    "situation: no way of helping was specified."
)


class DebugDefaultChange(Contract):
    mode: Literal["hint", "example", "wait", "clear"]
    quote: LearnerQuote
    condition_quote: LearnerQuote | None = Field(default=None, exclude_if=lambda v: v is None)


class DebugHelpProposal(Contract):
    """Model judgment; the host resolves defaults and attributed evidence."""

    mode: DebugMode
    source: Literal["request", "once", "default", "situation"] = Field(description=(
        HELP_SOURCE_CHOICES + " "
        "default: the host applied a saved preference because the manner was unspecified."
    ))
    quote: LearnerQuote | None = None
    set_default: DebugDefaultChange | None = Field(default=None, exclude_if=lambda v: v is None)
    failed_run_id: UUID | None = None

    def resolve(self, default):
        decision = self.model_dump()
        if self.source not in {"request", "once"}:
            # The model chooses whether this is debugging and whether the learner made
            # a current choice. The host supplies provenance for an unspecified manner.
            default = default if not self.set_default else None
            decision.update(
                quote=None, source="default" if default else "situation",
                mode=default["mode"] if default else self.mode,
            )
        return DebugHelp.model_validate(decision)


class DebugHelp(DebugHelpProposal):
    """Checked private teaching decision for a current debugging exchange."""

    @model_validator(mode="after")
    def attributed(self):
        if (self.source in {"request", "once"}) != bool(self.quote):
            raise ValueError("Only a current learner choice carries its exact quote.")
        return self

    def learner_choice(self):
        if self.set_default:
            return {"source": "standing", **self.set_default.model_dump()}
        if self.quote:
            return self.model_dump(include={"mode", "source", "quote"})
        return None


TeachingSurface = Literal["conversation", "quiet", "anchor", "activity"]
FinishIntent = Literal["continue", "finish_requested", "uncertain"]


class ScopeChoiceError(ValueError):
    def __init__(self, field, message):
        super().__init__(message)
        self.path = field.split(".") if field else []


class DebugContextDecision(Contract):
    relation: Literal["continue", "new", "resolved", "topic_change", "none", "unknown"]
    quote: LearnerQuote | None = Field(
        default=None, description="Current words resolving the problem or changing the subject.",
    )


class TeachingScope(Contract):
    """The permitted learner-facing activity for one foreground node turn."""

    surface: TeachingSurface
    debug_help: DebugHelpProposal | None = None
    practice_choice: PracticeChoice | None = None
    debug_context: DebugContextDecision | None = Field(
        default=None, exclude_if=lambda v: v is None,
    )

    @classmethod
    def choice_schema(cls, surfaces):
        schema = cls.model_json_schema()
        schema["properties"]["surface"]["enum"] = list(surfaces)
        source = schema["$defs"]["DebugHelpProposal"]["properties"]["source"]
        source["enum"].remove("default")
        source["description"] = HELP_SOURCE_CHOICES
        return schema

    def resolve(self, *, debugging_default, anchor_available, surfaces=None):
        help_ = self.debug_help.resolve(debugging_default) if self.debug_help else None
        mode = help_.mode if help_ else None
        surface = self.surface
        # A proposed surface cannot grant access. Keep the help when its proposed
        # surface is unavailable, and deliver it through chat.
        if surfaces is not None and (
            surface not in surfaces or mode == "example" and surface == "quiet"
        ):
            surface = "conversation"
        if mode == "wait" or mode == "hint" and (surface != "anchor" or not anchor_available):
            surface = "quiet"
        return self.model_copy(update={"surface": surface, "debug_help": help_})


class CurrentDebugRequest(Contract):
    mode: DebugMode
    quote: LearnerQuote = Field(description="Exact clause naming how to help now.")
    condition_quote: LearnerQuote | None = Field(default=None, exclude_if=lambda v: v is None)
    # Decode scope responses already dispatched with the old wire format.
    limit_quote: SkipJsonSchema[LearnerQuote | None] = None


class DebugTurnHelp(Contract):
    fallback: DebugMode = Field(description="Help suitable now if there is no choice or default.")
    request: CurrentDebugRequest | None = Field(
        default=None,
        description="Null unless the current learner words specify a form of help.",
    )
    failed_run_id: UUID | None = None


class DebugCondition(Contract):
    id: UUID
    text: LearnerQuote


class DebugMemoryProposal(DebugDefaultChange):
    source: Literal["request", "standing"]
    condition: DebugCondition | None = Field(default=None, exclude_if=lambda v: v is None)


class RequestedNodeWrapUp(TeachingScope):
    wrap_up_request: LearnerQuote


class TeachingScopeChoice(Contract):
    """The current teaching decision and any explicit future setting."""

    surface: TeachingSurface = "conversation"
    debug_help: DebugTurnHelp | None = None
    debug_default_change: DebugDefaultChange | None = None
    practice_choice: PracticeChoice | None = None
    wrap_up_request: LearnerQuote | None = Field(
        default=None, description="Exact current request to end this lesson now, if any.",
    )

    @field_validator("surface", mode="before")
    @classmethod
    def unavailable_surface_is_conversation(cls, value):
        return value if value in get_args(TeachingSurface) else "conversation"

    @field_validator("debug_default_change", mode="wrap")
    @classmethod
    def optional_evidence(cls, value, handler):
        try:
            return handler(value)
        except ValidationError:
            return None

    def resolve(self, *, messages, debugging_default, anchor_available, surfaces,
                legacy_limit=False, allow_wrap_up=False):
        help_, standing = self.debug_help, self.debug_default_change
        request = help_.request if help_ else None
        if request and not any(request.quote in text for text in messages):
            request = None
        if standing and not any(standing.quote in text for text in messages):
            standing = None
        limited = legacy_limit and request and request.limit_quote
        memory = None
        if standing:
            memory = DebugMemoryProposal(source="standing", **standing.model_dump())
        if allow_wrap_up and self.wrap_up_request and any(
            self.wrap_up_request in text for text in messages
        ):
            return RequestedNodeWrapUp(surface="conversation", wrap_up_request=self.wrap_up_request,
                                       practice_choice=self.practice_choice), memory
        if not standing and request and not limited:
            # Eligibility is decided separately from the effective help for this reply.
            memory = DebugMemoryProposal(
                source="request", mode=request.mode, quote=request.quote,
                condition_quote=request.condition_quote,
            )
        proposal = None
        if help_ or standing:
            mode, source, quote = ("wait" if standing else help_.fallback), "situation", None
            if request:
                mode, quote = request.mode, request.quote
                source = "once" if limited else "request"
            proposal = DebugHelpProposal(
                mode=mode, source=source, quote=quote, set_default=standing,
                failed_run_id=help_.failed_run_id if help_ else None,
            )
        scope = TeachingScope(
            surface=self.surface,
            practice_choice=self.practice_choice,
            debug_help=proposal,
        )
        return scope.resolve(
            debugging_default=debugging_default, anchor_available=anchor_available,
            surfaces=surfaces,
        ), memory


class DebugObservation(Contract):
    offer_quote: LearnerQuote | None = Field(
        description="Copy the Tutor's invitation to choose this manner, or null if none.",
    )
    limit_quote: LearnerQuote | None = Field(
        description="Only the time expression restricting the manner of help; null if absent.",
    )
    uncertain: bool = Field(description="True when the evidence does not settle attribution.")
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]


class ObservedScopeChoice(TeachingScopeChoice):
    observation: DebugObservation | None = Field(
        default=None, description="Required for current debugging, even when nothing counts.",
    )

    @field_validator("observation", mode="wrap")
    @classmethod
    def valid_observation_or_none(cls, value, handler):
        try:
            return handler(value)
        except ValidationError:
            return None

    def record_observation(self, scope, proposal, previous, messages):
        """Return a private turn receipt and the only choice eligible for habit aggregation."""
        help_ = scope.debug_help
        standing = proposal if proposal and proposal.source == "standing" else None
        if not self.debug_help or isinstance(scope, RequestedNodeWrapUp):
            return None, standing
        observation = self.observation
        quote = help_.quote if help_ else None
        kind, note = "uncertain", None
        if observation:
            if self.debug_help.request and not quote:
                note = "无法核对当轮帮助方式的原话。"
            elif (observation.offer_quote
                  and observation.offer_quote not in previous.get("text", "")):
                note = "无法核对上一条回复中的邀请。"
            elif (observation.limit_quote
                  and not any(observation.limit_quote in s for s in messages)):
                note = "无法核对学员限定时效的原话。"
            elif not observation.uncertain:
                if not quote:
                    kind = "unspecified"
                elif observation.limit_quote:
                    kind = "one_off"
                elif observation.offer_quote:
                    kind = "offered"
                elif previous["complete"]:
                    kind = "independent"
                else:
                    note = "上一条回复记录不完整。"
        record = {
            **(observation.model_dump(exclude_none=True) if observation else
               {"reason": "未收到格式有效的观察及理由。", "uncertain": True}),
            "kind": kind, "eligible": kind == "independent",
            **({"check_note": note} if note else {}),
            **({"mode": help_.mode, "quote": quote} if quote else {}),
            **({"preceding_reply_id": previous["turn_id"]} if previous.get("turn_id") else {}),
        }
        return record, standing or (proposal if record["eligible"] else None)


class ContextualScopeChoice(ObservedScopeChoice):
    """Keep the ongoing problem and the learner's manner request separate from the surface."""

    debug_context: DebugContextDecision
    help_request: CurrentDebugRequest | None = None
    matched_condition_id: UUID | None = Field(
        default=None, description="ID of the supplied condition that applies now, or null.",
    )

    def with_context(self, previous, messages):
        relation = self.debug_context.relation
        prior = previous.get("debug_help")
        if relation == "continue" and not prior:
            raise ScopeChoiceError(
                "debug_context.relation",
                "No preceding debugging help was delivered. Use new with a help mode for a "
                "new problem, none for unrelated teaching, or unknown if unclear.",
            )
        if relation == "none" and prior:
            raise ScopeChoiceError(
                "debug_context.relation",
                "The preceding reply provided debugging help, so none is invalid. Use continue "
                "for the same problem, new for another, resolved or topic_change with an exact "
                "current debug_context.quote for closure, or unknown if unclear.",
            )
        if relation in {"resolved", "topic_change"} and not (
            self.debug_context.quote
            and any(self.debug_context.quote in message for message in messages)
        ):
            raise ScopeChoiceError(
                "debug_context.quote",
                "For resolved or topic_change quote the current words that establish this "
                "transition. Use unknown when the learner has not established it.",
            )
        active = relation in {"continue", "new", "unknown"}
        request = self.help_request
        help_ = self.debug_help
        if active:
            if not help_:
                mode = (
                    request.mode if request else
                    prior["mode"] if relation == "continue" and prior else None
                )
                if not mode and relation != "unknown":
                    raise ScopeChoiceError(
                        "debug_help.fallback",
                        "A new debugging question needs a provisional mode: hint, example or wait.",
                    )
                help_ = DebugTurnHelp(fallback=mode) if mode else None
            if help_:
                help_ = help_.model_copy(update={"request": request})
        elif help_ or request:
            raise ScopeChoiceError(
                "debug_context.relation",
                "Debugging help needs an active problem. Choose new, continue or unknown, "
                "or omit debug_help and help_request when no help is requested.",
            )
        standing = self.debug_default_change
        if standing and standing.condition_quote and not any(
            standing.condition_quote in message for message in messages
        ):
            standing = None
        return self.model_copy(update={"debug_help": help_, "debug_default_change": standing})

    def bind_condition(self, proposal, preferences, messages, turn_id):
        if not proposal or not proposal.condition_quote:
            return proposal, None
        phrase = proposal.condition_quote
        if not any(phrase in message for message in messages):
            return None, "无法核对学员限定适用情境的原话。"
        condition = next(
            (item for item in preferences["conditions"]
             if item["id"] == str(self.matched_condition_id)), None,
        ) if self.matched_condition_id else None
        return proposal.model_copy(update={"condition": DebugCondition(
            id=condition["id"] if condition else turn_id,
            text=condition["text"] if condition else phrase,
        )}), None


class PacedLearningReply(LearningReply):
    pacing: TeachingPacing
    debug_help: DebugHelp | None = Field(default=None, exclude_if=lambda value: value is None)

    @model_validator(mode="after")
    def consistent_handoff(self):
        if self.debug_help and self.debug_help.mode == "wait" and (
            self.pacing.next_step != "wait_for_reply" or self.interaction.type != "none"
            or self.pacing.check_topic
        ):
            raise ValueError("Waiting to let the learner debug needs a quiet wait_for_reply.")
        if self.debug_help and self.debug_help.mode == "hint" and self.pacing.next_step not in {
            "wait_for_reply", "wait_for_action",
        }:
            raise ValueError("Leave the learner a turn after the debugging hint.")
        if self.interaction.type == "artifact" and self.pacing.next_step != "wait_for_action":
            raise ValueError("An introduced artifact needs wait_for_action")
        if self.interaction.type == "composer" and self.pacing.next_step != "wait_for_reply":
            raise ValueError("A composer question needs wait_for_reply")
        if self.pacing.check_topic and self.pacing.next_step not in {
            "wait_for_reply", "wait_for_action",
        }:
            raise ValueError("A teaching check must wait for the learner")
        return self
