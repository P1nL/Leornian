from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, Response

from leornian.agent_runtime.collaboration import Collaboration, SessionKey, WorkContext
from leornian.agent_runtime.user_waits import UserWait
from leornian.bootstrap.host import HostWorkflow
from leornian.modules.execution.local_files import (
    LocalChange,
    LocalEdit,
    LocalFiles,
    LocalText,
    LocalTree,
    OpenLocation,
)
from leornian.modules.execution.work_git import GitView, git_view
from leornian.modules.execution.work_operations import WorkGrant, WorkOperations, WorkReceipt
from leornian.modules.learning.portfolio_contracts import WorkSummary


def install(app, database, bearer, settings):
    workflow = HostWorkflow(database, settings)
    auth = Annotated[str, Depends(bearer)]

    @app.post("/v1/host/open", response_model=WorkSummary)
    def open_local(data: OpenLocation, token: auth):
        return workflow.open(token, data)

    @app.put("/v1/host/operations/{operation_id}/selection", status_code=204)
    def select_local(operation_id: UUID, data: OpenLocation, token: auth):
        workflow.select(token, operation_id, data)

    @app.delete("/v1/host/works/{work_id}", status_code=204)
    def detach_local(work_id: UUID, token: auth):
        workflow.detach(token, work_id)

    @app.get("/v1/host/works/{work_id}/tree", response_model=LocalTree)
    def local_tree(work_id: UUID, token: auth, path: str = ""):
        with workflow.access(token) as (connection, actor):
            return LocalFiles(connection, actor.id, work_id).tree(path)

    @app.get("/v1/host/works/{work_id}/file", response_model=LocalText)
    def local_file(work_id: UUID, path: str, token: auth):
        with workflow.access(token) as (connection, actor):
            return LocalFiles(connection, actor.id, work_id).read(path)

    @app.get("/v1/host/works/{work_id}/preview", response_class=Response)
    def preview_local_file(work_id: UUID, path: str, token: auth):
        with workflow.access(token) as (connection, actor):
            content, media = LocalFiles(connection, actor.id, work_id).preview(path)
            return Response(content, media_type=media, headers={
                "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
            })

    @app.put("/v1/host/works/{work_id}/file", response_model=LocalText)
    def write_local_file(work_id: UUID, data: LocalEdit, token: auth):
        with workflow.access(token) as (connection, actor):
            return LocalFiles(connection, actor.id, work_id, writing=True).edit(data)

    @app.get("/v1/host/works/{work_id}/changes/{change_id}", response_model=LocalChange)
    def local_change(work_id: UUID, change_id: UUID, token: auth):
        with workflow.access(token) as (connection, actor):
            return LocalFiles(connection, actor.id, work_id).change(change_id)

    @app.post("/v1/host/works/{work_id}/changes/{change_id}/undo", status_code=204)
    def undo_local_change(work_id: UUID, change_id: UUID, command_id: UUID, token: auth):
        with workflow.access(token) as (connection, actor):
            files = LocalFiles(connection, actor.id, work_id, writing=True)
            files.undo(change_id, command_id)

    @app.get("/v1/host/works/{work_id}/git", response_model=GitView)
    def view_git(work_id: UUID, view: Literal["status", "history", "diff"], token: auth):
        with workflow.access(token) as (connection, actor):
            return git_view(LocalFiles(connection, actor.id, work_id), view)

    @app.put("/v1/collaboration/context/{session_id}", status_code=204)
    def select_work_context(session_id: SessionKey, data: WorkContext, token: auth):
        workflow.bind(token, session_id, data)

    @app.get("/v1/host/works/{work_id}/permissions", response_model=list[WorkGrant])
    def work_permissions(work_id: UUID, session_id: str, token: auth):
        with workflow.access(token) as (connection, actor):
            session = Collaboration(connection, actor.id).get(session_id, "work")
            return WorkOperations(connection, actor.id).grants(work_id, session.generation)

    @app.delete("/v1/host/works/{work_id}/permissions/{grant_id}", status_code=204)
    def revoke_work_permission(work_id: UUID, grant_id: UUID, token: auth):
        with workflow.access(token) as (connection, actor):
            WorkOperations(connection, actor.id).revoke(work_id, grant_id)

    @app.get("/v1/host/operations/{operation_id}", response_model=WorkReceipt)
    def read_host_operation(operation_id: UUID, token: auth):
        with workflow.access(token) as (connection, actor):
            receipt = WorkOperations(connection, actor.id).receipt(operation_id)
            if receipt.work_id:
                LocalFiles(connection, actor.id, receipt.work_id)
            return receipt.model_copy(update={
                "approval_seconds": UserWait.approval_seconds(connection, actor.id, operation_id),
            })

    @app.post("/v1/host/operations/{operation_id}/cancel", status_code=204)
    def stop_host_operation(operation_id: UUID, token: auth):
        with workflow.access(token) as (connection, actor):
            WorkOperations(connection, actor.id).cancel(operation_id)
