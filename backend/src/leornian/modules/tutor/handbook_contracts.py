from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from leornian.shared_kernel.contracts import Contract

Kind = Literal["strategy", "misconception", "follow_up"]
Signal = Literal["teaching", "feedback", "finish", "portfolio", "assessment"]
Advice = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]


class HandbookSource(Contract):
    kind: Signal
    node_key: str
    ref: UUID
    detail: str


class HandbookEntry(Contract):
    id: UUID
    kind: Kind
    node_key: str | None
    text: Advice
    origin: Literal["model", "learner"]
    sources: list[HandbookSource]
    updated_at: datetime


class TutorHandbook(Contract):
    plan_id: UUID
    revision_id: UUID
    revision: int
    version: int
    enabled: bool
    entries: list[HandbookEntry]
    status: Literal["idle", "queued", "dispatching", "ready", "failed", "unknown", "stale"]
    error_code: str | None
    updated_at: datetime | None


class HandbookChange(Contract):
    revision_id: UUID
    expected_version: int = Field(ge=0, strict=True)
    action: Literal["correct", "remove", "enable", "disable"]
    entry_id: UUID | None = None
    text: Advice | None = None

    @model_validator(mode="after")
    def check_action(self) -> Self:
        if (self.action in {"correct", "remove"}) != (self.entry_id is not None):
            raise ValueError("Only an entry change requires an entry ID.")
        if (self.action == "correct") != (self.text is not None) or "\x00" in (self.text or ""):
            raise ValueError("Provide replacement text only for a correction.")
        return self


class HandbookCitation(Contract):
    index: int = Field(strict=True, ge=1)
    quote: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=180)]


class HandbookProposal(Contract):
    kind: Kind
    node_key: str | None
    text: Advice
    sources: list[HandbookCitation] = Field(min_length=1, max_length=3)


class HandbookDelta(Contract):
    updates: list[HandbookProposal] = Field(max_length=6)
    retire: list[UUID] = Field(max_length=6)
