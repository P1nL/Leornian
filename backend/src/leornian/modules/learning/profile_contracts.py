from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from leornian.modules.learning.contracts import Responsibility, Verification
from leornian.shared_kernel.contracts import Contract

HelpLevel = Literal["A0", "A1", "A2", "A3", "A4", "A5"]
HelpPolicy = Literal["adaptive", "A0", "A1", "A2", "A3", "A4", "A5"]
ReflectionText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=800)]


class LearningReflection(Contract):
    decision: ReflectionText
    verification: ReflectionText
    assistance: HelpLevel | None

    @model_validator(mode="after")
    def has_observation(self) -> Self:
        if not (self.decision or self.verification or self.assistance):
            raise ValueError("Use null to clear a reflection.")
        return self


class UpdateNodeLearningProfile(Contract):
    expected_version: int = Field(ge=0, strict=True)
    help_policy: HelpPolicy
    reflection: LearningReflection | None
    disputed_prior: list[UUID] | None = None
    use_prior: bool | None = Field(default=None, strict=True)


class ProfileEvidence(Contract):
    source: Literal[
        "teaching", "assessment", "assistance", "model", "reflection", "agreement", "portfolio",
    ]
    detail: str
    occurred_at: datetime
    receipt_id: UUID


class ProfileDimension(Contract):
    dimension: Literal["progress", "independence", "collaboration", "outcome"]
    summary: str
    evidence: list[ProfileEvidence]


class PriorLearningEvidence(Contract):
    course: str
    revision: int
    node: str
    competency: str
    dimension: Literal["concept", "execution"]
    status: Literal["prior_gate_pass", "needs_recheck"]
    detail: str
    occurred_at: datetime
    receipt_id: UUID


class NodeLearningProfile(Contract):
    node_key: str
    version: int
    help_policy: HelpPolicy
    reflection: LearningReflection | None
    dimensions: list[ProfileDimension]
    prior_evidence: list[PriorLearningEvidence]
    disputed_prior: list[UUID] = Field(default_factory=list)
    use_prior: bool = True


class TargetResult(Contract):
    node_key: str
    competency: str
    responsibility: Responsibility
    criterion: str
    verification: Verification | None
    status: Literal["met", "pending", "needs_review"]
    detail: str
    receipt_id: UUID | None = None
    work_id: UUID | None = None
    version_id: UUID | None = None


class CourseAcceptance(Contract):
    status: Literal["complete", "pending", "needs_review"]
    criteria: list[TargetResult]


class LearningProfile(Contract):
    revision_id: UUID
    plan_id: UUID
    revision: int
    nodes: list[NodeLearningProfile]
    acceptance: CourseAcceptance | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )
