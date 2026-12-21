from datetime import datetime
from typing import Annotated, Literal, Protocol
from uuid import UUID

from pydantic import Field, StringConstraints, ValidationError, field_validator

from leornian.modules.execution.contracts import PROJECT_ENTRYPOINTS, ProjectLanguage, ProjectSource
from leornian.modules.identity.contracts import Actor
from leornian.modules.learning.contracts import NodeKey, ShortText
from leornian.modules.learning.personal_notes import NoteSuggestion, NoteSuggestionInput
from leornian.shared_kernel.contracts import Contract

PortfolioNote = Annotated[str, StringConstraints(max_length=4000)]


def snapshot_project(files: dict[str, str] | None) -> ProjectSource | None:
    """Offer the isolated project profile only for an unambiguous frozen entry."""
    if not files:
        return None
    entries = [(language, name) for language, name in PROJECT_ENTRYPOINTS.items() if name in files]
    if not entries:
        entries = [
            (language, path) for language, name in PROJECT_ENTRYPOINTS.items()
            for path in files if path.endswith("." + name.rsplit(".", 1)[1])
        ]
    if len(entries) != 1:
        return None
    language, entry = entries[0]
    try:
        return ProjectSource.model_validate({
            "language": language, "entrypoint": entry,
            "files": [{"path": path, "content": files[path]} for path in sorted(files)],
        })
    except ValidationError:
        # Framework projects outside the Runner contract stay on the host.
        return None


class WorkNode(Contract):
    plan_revision: int = Field(ge=1, strict=True)
    node_key: NodeKey


class WorkLink(WorkNode):
    plan_id: UUID


class WorkCreate(Contract):
    title: ShortText
    link: WorkLink | None = None

    @field_validator("title")
    @classmethod
    def valid_title(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("Enter a plain text title.")
        return value


class WorkSummary(Contract):
    id: UUID
    title: str
    kind: Literal["internal", "local"]
    opened_at: datetime
    links: list[WorkLink]


class WorkAnchor(Contract):
    link: WorkLink | None = None
    path: str = Field(default="", max_length=1024)
    start_offset: int = Field(default=0, ge=0, le=2147483647)
    selection_length: int = Field(default=0, ge=0, le=1000000)
    revision: str = Field(default="", max_length=128)

    @field_validator("path", "revision")
    @classmethod
    def valid_identifier(cls, value: str) -> str:
        if "\x00" in value or len(value.encode("utf-8")) > 1536:
            raise ValueError("Invalid work reference.")
        return value


class WorkDiscussion(WorkAnchor):
    session_id: str


class WorkThread(Contract):
    session_id: str
    related: list[WorkDiscussion] = Field(default_factory=list)


class VersionSource(Contract):
    parent_version_id: UUID | None
    reused_version_id: UUID | None = None
    title: ShortText


class PortfolioContribution(VersionSource, WorkNode):
    pass


class WorkText(VersionSource):
    content: str = Field(max_length=100000)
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

    @field_validator(
        "title", "content", "decisions", "verification", "assistance_details", "sources",
    )
    @classmethod
    def text_only(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("Portfolio entries must be plain text.")
        return value


class WorkSave(WorkText):
    expected_revision: int = Field(ge=0, strict=True)
    link: WorkLink | None = None


class WorkPublish(WorkSave):
    local_revisions: dict[str, str] | None = Field(default=None, min_length=1)


class WorkDocument(WorkText):
    work_id: UUID
    id: UUID | None
    revision: int
    link: WorkLink | None


class WorkVersion(WorkText):
    work_id: UUID
    id: UUID
    version: int
    created_at: datetime
    link: WorkLink | None
    local_files: dict[str, str] | None = None
    git_commit: str | None = None
    git_changes: list[str] | None = None
    runner_language: ProjectLanguage | None = None


class WorkVersionSummary(VersionSource):
    id: UUID
    version: int
    created_at: datetime
    link: WorkLink | None


class PortfolioSubmission(WorkText, WorkNode):
    @field_validator("content")
    @classmethod
    def require_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Include the work being submitted.")
        return value


class PortfolioDraftInput(PortfolioSubmission):
    expected_revision: int = Field(default=0, ge=0, strict=True)


class PortfolioDraft(WorkText, WorkNode):
    id: UUID
    plan_id: UUID
    work_id: UUID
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
    work_id: UUID
    version: int
    created_at: datetime


class PortfolioVersion(PortfolioSubmission, PortfolioSummary):
    local_files: dict[str, str] | None = None
    git_commit: str | None = None
    git_changes: list[str] | None = None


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
