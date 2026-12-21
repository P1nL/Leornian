from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints

from leornian.shared_kernel.contracts import Contract

ReviewLevel = Literal["stage", "course"]
Verdict = Literal["met", "revise", "unverified"]
Comment = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)]


class PortfolioReviewInput(Contract):
    level: ReviewLevel


class PortfolioCriterion(Contract):
    node_key: str
    competency: str
    criterion: str
    framework: str | None
    definition_id: str | None = None
    definition_version: str | None = None
    professional_standard: str | None = None
    responsibility: str | None = None
    depth: int | None = None
    transfer: str | None = None
    learner: str | None = None
    ai: str | None = None


class PortfolioFinding(Contract):
    index: int = Field(ge=1, strict=True)
    verdict: Verdict
    evidence: str = Field(max_length=600)
    feedback: Comment
    decision_evidence: str = Field(default="", max_length=600)
    verification_evidence: str = Field(default="", max_length=600)
    ai_evidence: str = Field(default="", max_length=600)


class PortfolioOpinion(Contract):
    summary: Comment
    next_step: Comment
    checks: list[PortfolioFinding] = Field(min_length=1)


class PortfolioCheck(Contract):
    node_key: str
    competency: str
    criterion: str
    verdict: Verdict
    evidence: str
    feedback: str
    source_file: str | None = None
    source_line: int | None = None


class PortfolioResult(Contract):
    status: Literal["accepted", "revision_needed", "insufficient_evidence"]
    summary: str
    next_step: str
    checks: list[PortfolioCheck]


class PortfolioReview(Contract):
    id: UUID
    version_id: UUID
    level: ReviewLevel
    run_id: UUID
    execution_command_id: UUID | None = None
    status: Literal[
        "queued", "running", "accepted", "revision_needed", "insufficient_evidence",
        "failed", "cancelled", "blocked_unknown",
    ]
    error_code: str | None
    model: str | None
    summary: str | None
    next_step: str | None
    checks: list[PortfolioCheck]
    created_at: datetime
    completed_at: datetime | None
