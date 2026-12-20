from datetime import datetime
from typing import Annotated, Literal, Protocol
from uuid import UUID

from pydantic import Field, StringConstraints, field_validator

from leornian.modules.execution.contracts import ProjectSource
from leornian.modules.identity.contracts import Actor
from leornian.modules.learning.contracts import NodeKey, ShortText
from leornian.modules.learning.personal_notes import NoteSuggestion, NoteSuggestionInput
from leornian.shared_kernel.contracts import Contract

PortfolioNote = Annotated[str, StringConstraints(max_length=4000)]


class PortfolioContribution(Contract):
    plan_revision: int = Field(ge=1, strict=True)
    node_key: NodeKey
    parent_version_id: UUID | None
    reused_version_id: UUID | None = None
    title: ShortText


class PortfolioSubmission(PortfolioContribution):
    content: str = Field(min_length=1, max_length=100000)
    project: ProjectSource | None = None
    decisions: PortfolioNote = ""
    verification: PortfolioNote = ""
    assistance: Literal["independent", "ai_assisted", "other_help", "unknown"] = "unknown"
    assistance_details: PortfolioNote = ""
    scope: Literal["simulation", "local", "real", "unknown"] = "unknown"
    sources: PortfolioNote = ""

    @field_validator("project")
    @classmethod
    def editable_source(cls, value):
        if value and any(item.read_only or "\x00" in item.content for item in value.files):
            raise ValueError("Course work requires editable text files.")
        return value

    @field_validator("content")
    @classmethod
    def require_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Include the work being submitted.")
        return value

    @field_validator(
        "title", "content", "decisions", "verification", "assistance_details", "sources",
    )
    @classmethod
    def text_only(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("Portfolio entries must be plain text.")
        return value


class PortfolioDraftInput(PortfolioSubmission):
    expected_revision: int = Field(default=0, ge=0, strict=True)


class PortfolioDraft(PortfolioSubmission):
    id: UUID
    plan_id: UUID
    revision: int


class PortfolioEditInput(NoteSuggestionInput):
    draft_id: UUID
    path: str = Field(min_length=1, max_length=160)


class PortfolioEdit(NoteSuggestion):
    draft_id: UUID
    path: str
    before_text: str
    replacement: str | None
    accepted: bool | None


class PortfolioSummary(PortfolioContribution):
    id: UUID
    plan_id: UUID
    version: int
    created_at: datetime


class PortfolioVersion(PortfolioSubmission, PortfolioSummary):
    pass


class PortfolioHistory(Contract):
    plan_id: UUID
    plan_revision: int
    versions: list[PortfolioSummary]
    has_draft: bool = False


class PortfolioFacade(Protocol):
    def draft(self, actor: Actor, plan_id: UUID) -> PortfolioDraft | None: ...
    def save_draft(
        self, actor: Actor, plan_id: UUID, data: PortfolioDraftInput,
    ) -> PortfolioDraft: ...
    def history(self, actor: Actor, plan_id: UUID) -> PortfolioHistory: ...
    def get_version(
        self, actor: Actor, version_id: UUID, *, active: bool = False,
    ) -> PortfolioVersion: ...
    def submit(
        self, actor: Actor, plan_id: UUID, key: str, data: PortfolioSubmission,
    ) -> PortfolioVersion: ...
