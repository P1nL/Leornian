from sqlite3 import IntegrityError
from uuid import NAMESPACE_URL, uuid5

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from pydantic import BaseModel, Field

router = APIRouter()
DOCUMENT_PREFIX = "rd_"


def reader_records(catalog):
    offset = 0
    while True:
        rows = catalog.list_workspaces(limit=100, offset=offset)
        yield from rows
        if len(rows) < 100:
            return
        offset += len(rows)


async def topic_library():
    from deeptutor.api.routers.reading import get_workspace
    from deeptutor.multi_user.learning_access import current_learning_policy
    from deeptutor.reading import ReadingCatalogStore
    from deeptutor.services.workspace import get_content_workspace_service
    from deeptutor.services.workspace.context import current_workspace_id

    origin = current_workspace_id()
    name = next(
        (item["display_name"] for item in get_content_workspace_service().list_workspaces()
         if item["workspace_id"] == origin),
        "",
    )
    restricted = current_learning_policy() is not None
    items = []
    for row in reader_records(ReadingCatalogStore()):
        if row.workspace_id.startswith(DOCUMENT_PREFIX):
            continue
        item = (await get_workspace(row.workspace_id))["workspace"] if restricted else row.to_dict()
        items.append({**item, "content_workspace_id": origin, "content_workspace_name": name})
    return {"items": items, "unavailable_workspaces": [], "can_create": True}


@router.get("/workspaces/index")
def reader_index():
    from deeptutor.multi_user.learning_access import assert_learning_material
    from deeptutor.reading import ReadingCatalogStore

    labels = []
    for row in reader_records(ReadingCatalogStore()):
        if row.workspace_id.startswith(DOCUMENT_PREFIX):
            if not row.tabs:
                continue
            try:
                assert_learning_material(row.tabs[0].material.material_id)
            except PermissionError:
                continue
        labels.append({"workspace_id": row.workspace_id, "title": row.title})
    return {"collections": labels}


def document_workspace(catalog, material_id: str):
    material = catalog.get_material(material_id)
    if material is None:
        raise HTTPException(404, "Reading material not found")
    identity = f"leornian:reading:{material_id}:{material.created_at}"
    key = DOCUMENT_PREFIX + uuid5(NAMESPACE_URL, identity).hex
    workspace = catalog.get_workspace(key)
    if workspace is None:
        try:
            workspace = catalog.create_workspace(
                material.title or material.filename, [material_id], workspace_id=key
            )
        except IntegrityError:
            workspace = catalog.get_workspace(key)
            if workspace is None:
                raise
    if [tab.material.material_id for tab in workspace.tabs] != [material_id]:
        raise HTTPException(409, "Reading material does not match this reader")
    return workspace


@router.post("/materials/{material_id}/open")
def open_document(material_id: str):
    from deeptutor.multi_user.learning_access import assert_learning_material
    from deeptutor.reading import ReadingCatalogStore, ReadingError

    try:
        assert_learning_material(material_id)
        workspace = document_workspace(ReadingCatalogStore(), material_id)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except ReadingError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"workspace_id": workspace.workspace_id}


class LibraryLinks(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=50)


@router.post("/library/links", status_code=202)
async def import_links(payload: LibraryLinks, background_tasks: BackgroundTasks):
    from deeptutor.multi_user.learning_access import assert_learning_material
    from deeptutor.reading import ReadingCatalogStore, ReadingError, ReadingStore
    from deeptutor.reading.ingestion import ReadingIngestionService

    try:
        assert_learning_material("", upload=True)
        catalog = ReadingCatalogStore()
        service = ReadingIngestionService(ReadingStore(catalog.root), catalog)
        materials = [service.queue_url(url) for url in payload.urls]
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except ReadingError as exc:
        raise HTTPException(400, str(exc)) from exc
    for material in materials:
        background_tasks.add_task(service.process_url, material.material_id)
    return {"material_ids": [material.material_id for material in materials]}


async def protect_document(request: Request):
    workspace_id = request.path_params.get("workspace_id", "")
    if workspace_id.startswith(DOCUMENT_PREFIX):
        from deeptutor.multi_user.learning_access import assert_learning_material
        from deeptutor.reading import ReadingCatalogStore

        workspace = ReadingCatalogStore().get_workspace(workspace_id)
        if not workspace or len(workspace.tabs) != 1:
            raise HTTPException(404, "Reading material not found")
        try:
            assert_learning_material(workspace.tabs[0].material.material_id)
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        path = request.scope["route"].path.split("/workspaces/{workspace_id}", 1)[-1]
        if request.method != "GET" and (not path or path.startswith("/materials")):
            raise HTTPException(409, "A single-document reader is not a topic")
    elif request.method == "POST" and request.url.path.endswith(
        ("/library/import-urls", "/library/import-zim-article")
    ):
        body = await request.json()
        target = body.get("workspace_id", "") if isinstance(body, dict) else ""
        if str(target).strip().startswith(DOCUMENT_PREFIX):
            raise HTTPException(409, "Import materials into a topic instead")
