import asyncio
import sqlite3
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header

from leornian.bootstrap.portfolio_works import WorkLibrary
from leornian.entrypoints.dialogue import ordinary_store
from leornian.modules.learning.portfolio_contracts import (
    WorkAnchor,
    WorkCreate,
    WorkDocument,
    WorkLink,
    WorkPublish,
    WorkSave,
    WorkSummary,
    WorkThread,
    WorkVersion,
    WorkVersionSummary,
)
from leornian.shared_kernel.errors import BusinessError


def install_work_library(app, database, bearer, settings):
    library = WorkLibrary(database, settings)
    auth = Annotated[str, Depends(bearer)]

    @app.get("/v1/works", response_model=list[WorkSummary])
    def list_works(token: auth):
        return library.catalog(token)

    @app.post("/v1/works", response_model=WorkSummary)
    def create_work(
        data: WorkCreate, token: auth, key: Annotated[UUID, Header(alias="Idempotency-Key")],
    ):
        return library.create(token, key, data)

    @app.post("/v1/works/{work_id}/open", response_model=WorkSummary)
    def open_work(work_id: UUID, token: auth):
        return library.open(token, work_id)

    @app.post("/v1/works/{work_id}/threads", response_model=WorkThread)
    async def work_thread(work_id: UUID, data: WorkAnchor, token: auth):
        from deeptutor.multi_user.context import get_current_user
        from deeptutor.multi_user.models import LOCAL_ADMIN_ID
        from deeptutor.services.session import get_session_store

        if get_current_user().id != LOCAL_ADMIN_ID:
            raise BusinessError("not_found", "请在对应的本机工作区打开作品。")
        thread, title = await asyncio.to_thread(library.thread, token, work_id, data)
        store = get_session_store()
        if not await store.get_session(thread.session_id):
            try:
                await store.create_session(session_id=thread.session_id, title=title)
            except sqlite3.IntegrityError:
                # A concurrent tab may have initialized this exact conversation first.
                if not await store.get_session(thread.session_id):
                    raise
            await store.update_session_preferences(
                thread.session_id, {
                    "leornian_work_id": str(work_id), "leornian_work_path": data.path,
                },
            )
        await ordinary_store(thread.session_id)
        return thread

    @app.put("/v1/works/{work_id}/links", response_model=WorkSummary)
    def associate_work(work_id: UUID, data: WorkLink, token: auth):
        return library.link(token, work_id, data)

    @app.delete("/v1/works/{work_id}/links", response_model=WorkSummary)
    def remove_work_link(work_id: UUID, data: WorkLink, token: auth):
        return library.link(token, work_id, data, remove=True)

    @app.get("/v1/works/{work_id}/document", response_model=WorkDocument)
    def read_work(work_id: UUID, token: auth):
        return library.read(token, work_id)

    @app.put("/v1/works/{work_id}/document", response_model=WorkDocument)
    def save_work(work_id: UUID, data: WorkSave, token: auth):
        return library.save(token, work_id, data)

    @app.get("/v1/works/{work_id}/versions", response_model=list[WorkVersionSummary])
    def list_work_versions(work_id: UUID, token: auth):
        return library.versions(token, work_id)

    @app.get("/v1/works/{work_id}/versions/{version_id}", response_model=WorkVersion)
    def read_work_version(work_id: UUID, version_id: UUID, token: auth):
        return library.version(token, work_id, version_id)

    @app.post("/v1/works/{work_id}/versions", response_model=WorkVersion)
    def publish_work_version(
        work_id: UUID, data: WorkPublish, token: auth,
        key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)],
    ):
        return library.publish(token, work_id, key, data)
