from typing import Annotated
from uuid import UUID

from fastapi import Depends, Response

from leornian.bootstrap.note_suggestions import NoteSuggestions
from leornian.bootstrap.portfolio import PortfolioWorkflow
from leornian.bootstrap.portfolio_runs import PortfolioRuns
from leornian.entrypoints.portfolio_works import install_work_library
from leornian.modules.execution.portfolio_contracts import (
    PortfolioRun,
    PortfolioRunInput,
    PortfolioSnapshot,
)
from leornian.modules.learning.portfolio_contracts import (
    PortfolioDraft,
    PortfolioDraftInput,
    PortfolioEdit,
    PortfolioEditInput,
)


def install_portfolio_runs(app, database, bearer, settings=None):
    install_work_library(app, database, bearer, settings)
    portfolio = PortfolioWorkflow(database)
    runs = PortfolioRuns(database)
    edits = NoteSuggestions(database, settings)
    token_type = Annotated[str, Depends(bearer)]

    @app.get("/v1/plans/{plan_id}/portfolio/draft", response_model=PortfolioDraft | None)
    def get_portfolio_draft(plan_id: UUID, token: token_type):
        return portfolio.draft(token, plan_id)

    @app.post("/v1/plans/{plan_id}/portfolio/draft", response_model=PortfolioDraft)
    def save_portfolio_draft(plan_id: UUID, data: PortfolioDraftInput, token: token_type):
        return portfolio.save_draft(token, plan_id, data)

    draft_path = "/v1/plans/{plan_id}/portfolio/draft"

    @app.get(draft_path + "/{draft_id}/runs", response_model=list[PortfolioRun])
    def list_portfolio_draft_runs(plan_id: UUID, draft_id: UUID, token: token_type):
        return runs.list(token, draft_id, draft_plan_id=plan_id)

    @app.post(draft_path + "/{draft_id}/runs", response_model=PortfolioRun, status_code=202)
    def run_portfolio_draft(
        plan_id: UUID, draft_id: UUID, data: PortfolioRunInput, token: token_type,
    ):
        return runs.submit(token, draft_id, data, draft_plan_id=plan_id)

    @app.get(draft_path + "/{draft_id}/edits", response_model=list[PortfolioEdit])
    def portfolio_edits(plan_id: UUID, draft_id: UUID, token: token_type):
        return edits.project_edits(token, plan_id, draft_id)

    @app.post(draft_path + "/edits", response_model=PortfolioEdit, status_code=202)
    def suggest_portfolio_edit(plan_id: UUID, data: PortfolioEditInput, token: token_type):
        return edits.submit(token, None, data, plan_id=plan_id)

    @app.put(draft_path + "/edits/{request_id}", response_model=PortfolioDraft | None)
    def decide_portfolio_edit(
        plan_id: UUID, request_id: UUID, accept: bool, token: token_type,
    ):
        return edits.decide_project_edit(token, plan_id, request_id, accept)

    @app.get("/v1/plans/{plan_id}/portfolio/snapshots", response_model=list[PortfolioSnapshot])
    def portfolio_snapshots(plan_id: UUID, token: token_type, work_id: UUID | None = None):
        return runs.snapshots(token, plan_id, work_id)

    @app.get("/v1/portfolio/versions/{version_id}/changes", response_model=str)
    def portfolio_changes(version_id: UUID, base_id: UUID, token: token_type):
        return portfolio.changes(token, version_id, base_id)

    @app.get(
        "/v1/portfolio/versions/{version_id}/runs/{command_id}/delivery", response_class=Response,
    )
    def download_portfolio_delivery(version_id: UUID, command_id: UUID, token: token_type):
        return Response(
            content=runs.delivery(token, version_id, command_id), media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="portfolio-{version_id}.zip"'},
        )

    @app.get("/v1/portfolio/versions/{version_id}/runs", response_model=list[PortfolioRun])
    def list_portfolio_runs(version_id: UUID, token: token_type):
        return runs.list(token, version_id)

    @app.post(
        "/v1/portfolio/versions/{version_id}/runs", status_code=202, response_model=PortfolioRun,
    )
    def run_portfolio(version_id: UUID, data: PortfolioRunInput, token: token_type):
        return runs.submit(token, version_id, data)
