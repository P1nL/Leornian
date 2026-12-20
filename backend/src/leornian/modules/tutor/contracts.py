from datetime import datetime
from typing import Literal, Protocol
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from leornian.modules.identity.contracts import Actor
from leornian.modules.knowledge.contracts import MaterialRef
from leornian.modules.tutor.composition_v2_contracts import PresentationCapabilities
from leornian.modules.tutor.interaction_contracts import LearningInteraction, TeachingPacing
from leornian.modules.tutor.message_blocks import MessageBlock, message_blocks
from leornian.modules.tutor.thinking_contracts import ThinkingStep
from leornian.shared_kernel.contracts import Contract


class ConversationInput(Contract):
    goal_id: UUID


class StudiedNode(Contract):
    plan_id: UUID
    plan_revision: int
    node_key: str


class WorkspaceOrigin(Contract):
    session_id: str = Field(pattern=r"^[A-Za-z0-9_.:-]{1,160}$")
    message_id: int = Field(gt=0)


class StudyTransition(WorkspaceOrigin):
    goal: str = Field(min_length=3, max_length=240)
    confirmed: Literal[True]

    @field_validator("confirmed", mode="before")
    @classmethod
    def require_confirmation(cls, value):
        if value is not True:
            raise ValueError("Starting a course requires explicit learner confirmation.")
        return value


class TransitionReceipt(Contract):
    job_id: UUID
    conversation_id: UUID | None = None


class OriginAttachment(Contract):
    id: str
    filename: str
    size: int = Field(gt=0, le=20_000_000)
    revision: str


class OriginMessage(Contract):
    id: int
    role: Literal["user", "assistant"]
    content: str
    attachments: list[OriginAttachment] = Field(default_factory=list, exclude_if=lambda v: not v)


class Conversation(Contract):
    id: UUID
    goal_id: UUID
    created_at: datetime
    studied_nodes: list[StudiedNode] = []
    ended_nodes: list[StudiedNode] = Field(default_factory=list, exclude_if=lambda value: not value)
    hidden_from_recents: bool = False
    origin: WorkspaceOrigin | None = Field(default=None, exclude_if=lambda value: value is None)


class CourseConversation(Contract):
    id: UUID
    goal_id: UUID
    title: str
    archived: bool


class TeachingFocus(Contract):
    kind: Literal["goal", "node", "attempt"] = "goal"
    plan_id: UUID | None = None
    expected_plan_revision: int | None = Field(default=None, ge=1)
    node_key: str | None = None
    lesson_id: UUID | None = None
    assessment_receipt_id: UUID | None = None

    @model_validator(mode="after")
    def complete_binding(self):
        if self.kind in {"node", "attempt"} and not (
            self.plan_id and self.expected_plan_revision and self.node_key
        ):
            raise ValueError("A node/attempt focus needs an exact plan, revision and node.")
        if self.kind == "attempt" and not self.assessment_receipt_id:
            raise ValueError("An attempt focus needs an already public receipt.")
        if self.kind == "node" and self.assessment_receipt_id:
            raise ValueError("Use attempt focus to attach feedback.")
        if self.kind == "goal" and any(
            (
                self.plan_id,
                self.expected_plan_revision,
                self.node_key,
                self.lesson_id,
                self.assessment_receipt_id,
            )
        ):
            raise ValueError("Goal focus cannot carry hidden node bindings.")
        return self


ResponseLanguage = Literal[
    "en", "zh", "zh-tw", "ja", "ko", "es", "fr", "de", "ru", "pt", "it",
    "ar", "pl", "uk", "ms", "vi", "tr", "hi", "hu",
]


class CourseModelSelection(Contract):
    profile_id: str = Field(min_length=1, max_length=256)
    model_id: str = Field(min_length=1, max_length=256)
    reasoning_effort: Literal["none", "minimal", "low", "medium", "high", "xhigh", "max"] | None = (
        Field(default=None, exclude_if=lambda value: value is None)
    )


class TurnInput(Contract):
    llm_selection: CourseModelSelection | None = Field(default=None, exclude_if=lambda v: v is None)
    response_language: ResponseLanguage | None = Field(default=None, exclude_if=lambda v: v is None)
    selected_passage: MaterialRef | None = Field(default=None, exclude_if=lambda v: v is None)
    text: str = Field(min_length=1, max_length=4000)
    focus: TeachingFocus = TeachingFocus()
    learning_candidate_id: UUID | None = None
    teaching_session_revision: int | None = Field(default=None, ge=1)
    node_pacing: bool = Field(default=False, exclude_if=lambda value: not value)
    presentation_capabilities: PresentationCapabilities = Field(
        default_factory=PresentationCapabilities
    )

    @field_validator("text", mode="before")
    @classmethod
    def trim(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class PlanningInput(TurnInput):
    expected_revision: int = Field(ge=0)
    discussion: bool = False
    start_plan: bool = False
    expected_requirements_revision: int | None = Field(default=None, ge=1)


class PlanningState(Contract):
    requirements_revision: int = Field(ge=1)
    information_complete: bool = False
    missing_information: list[str] = Field(default_factory=list)
    plan_requested: bool = False
    start_action: bool = False
    material_goal: str | None = None
    material_topics: list[str] = Field(default_factory=list)
    material_gaps: list[str] = Field(default_factory=list)
    material_blocked: bool = False


class StageReply(Contract):
    id: UUID
    text: str
    created_at: datetime
    thinking_text: str | None = None
    thinking_steps: list[ThinkingStep] = Field(default_factory=list)


class Turn(Contract):
    selected_passage: MaterialRef | None = Field(default=None, exclude_if=lambda v: v is None)
    id: UUID
    user_text: str
    assistant_text: str | None
    created_at: datetime
    completed_at: datetime | None
    purpose: Literal["teaching", "planning", "lesson", "item_supply", "evaluation"] = "teaching"
    plan_base_revision: int | None = None
    lesson_request_id: UUID | None = None
    context_focus: TeachingFocus = TeachingFocus()
    learning_interaction: LearningInteraction | None = None
    pacing: TeachingPacing | None = None
    teaching_branch_id: UUID | None = None
    teaching_intent_id: UUID | None = None
    thinking_text: str | None = None
    thinking_steps: list[ThinkingStep] = Field(default_factory=list)
    stage_replies: list[StageReply] = Field(default_factory=list)
    material_demand_id: UUID | None = None
    planning_requested: bool = False
    planning_state: PlanningState | None = None
    content_blocks: list[MessageBlock] | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def published_blocks(self):
        if self.assistant_text and "```leornian-ui" in self.assistant_text and self.completed_at:
            try:
                blocks = message_blocks(self.assistant_text)
            except ValueError:
                return self
            if len(blocks) > 1 or blocks and blocks[0].kind != "markdown":
                object.__setattr__(self, "content_blocks", blocks)
        return self


class TutorQueries(Protocol):
    def list_conversations(self, actor: Actor) -> list[Conversation]: ...
    def turns(self, conversation_id: UUID) -> list[Turn]: ...
