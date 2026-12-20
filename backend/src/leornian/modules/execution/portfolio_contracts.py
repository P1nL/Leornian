from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from leornian.modules.execution.contracts import CaseOutput, PortfolioData, ProjectEnvironment
from leornian.shared_kernel.contracts import Contract


class PortfolioRunInput(Contract):
    command_id: UUID
    stdin: str = Field(default="", max_length=8192, pattern=r"^[^\x00]*$")
    expected_stdout: str | None = Field(default=None, max_length=4096, pattern=r"^[^\x00]*$")
    restore_from: UUID | None = None
    initial_data: PortfolioData | None = None

    @model_validator(mode="after")
    def one_source(self):
        if self.restore_from is not None and self.initial_data is not None:
            raise ValueError("Choose a saved snapshot or an initial file.")
        if self.initial_data and len(self.initial_data.encode()) > 65536:
            raise ValueError("Initial data exceeds 64 KiB.")
        return self


class PortfolioRun(PortfolioRunInput):
    version_id: UUID
    created_at: datetime
    reported_at: datetime | None
    environment: ProjectEnvironment
    status: Literal["queued", "running", "completed", "failed", "expired"]
    compilation: CaseOutput | None = None
    output: CaseOutput | None = None
    error_code: str | None = None
    verified: bool | None = None


class PortfolioSnapshot(Contract):
    command_id: UUID
    version: int
    created_at: datetime
    verified: bool | None
