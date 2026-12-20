from types import SimpleNamespace

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from leornian.entrypoints.workspace_reading import protect_document, router, topic_library


@pytest.fixture
def reading(tmp_path, monkeypatch):
    from deeptutor import reading
    from deeptutor.api.routers import reading as native
    from deeptutor.multi_user import learning_access

    catalog = reading.ReadingCatalogStore(tmp_path)
    for name in ("paper", "notes"):
        catalog.upsert_material(
            content_id=name, filename=f"{name}.pdf", title=name, source_kind="file", status="ready"
        )
    monkeypatch.setattr(reading, "ReadingCatalogStore", lambda: catalog)
    monkeypatch.setattr(native, "ReadingCatalogStore", lambda: catalog)
    monkeypatch.setattr(learning_access, "assert_learning_material", lambda *args, **kwargs: None)
    app = FastAPI()
    app.add_api_route("/api/dashboard/learning-library/reading", topic_library)
    app.include_router(router, prefix="/api/reading")
    app.include_router(
        native.router, prefix="/api/reading", dependencies=[Depends(protect_document)]
    )
    with TestClient(app) as client:
        yield catalog, client


def test_document_owns_same_conversation_after_topic_changes(reading):
    catalog, client = reading
    first = catalog.create_workspace("Research", ["notes", "paper"])
    second = catalog.create_workspace("Archive", ["paper"])
    catalog.attach_session(first.workspace_id, "comparison", active_material_id="paper")
    response = client.post("/api/reading/materials/paper/open")
    assert response.status_code == 200
    reader = response.json()["workspace_id"]
    assert reader not in {first.workspace_id, second.workspace_id}
    assert [tab.material.material_id for tab in catalog.get_workspace(reader).tabs] == ["paper"]
    assert catalog.list_sessions(reader) == []
    catalog.attach_session(reader, "question", active_material_id="paper")
    assert [row.session_id for row in catalog.list_sessions(first.workspace_id)] == ["comparison"]
    catalog.remove_material(first.workspace_id, "paper")
    catalog.delete_workspace(second.workspace_id)
    assert client.post("/api/reading/materials/paper/open").json()["workspace_id"] == reader
    assert [row.session_id for row in catalog.list_sessions(reader)] == ["question"]
    assert catalog.get_material("paper").filename == "paper.pdf"
    assert client.post("/api/reading/materials/notes/open").json()["workspace_id"] != reader


def test_document_cannot_become_a_topic_or_bypass_revoked_access(reading, monkeypatch):
    from deeptutor.multi_user import learning_access

    catalog, client = reading
    reader = client.post("/api/reading/materials/paper/open").json()["workspace_id"]
    path = f"/api/reading/workspaces/{reader}"
    assert client.post(path + "/materials", json={"material_id": "notes"}).status_code == 409
    assert client.delete(path + "/materials/paper").status_code == 409
    assert client.delete(path).status_code == 409
    assert client.post("/api/reading/library/import-urls", json={
        "urls": ["https://example.org/"], "workspace_id": reader,
    }).status_code == 409
    assert client.post("/api/reading/materials/missing/open").status_code == 404

    def revoked(material_id):
        raise PermissionError(material_id)

    monkeypatch.setattr(learning_access, "assert_learning_material", revoked)
    assert client.post("/api/reading/materials/notes/open").status_code == 403
    assert client.get(path).status_code == 403
    assert len(catalog.list_workspaces()) == 1


def test_library_link_does_not_create_a_topic(reading, monkeypatch):
    from deeptutor.reading.ingestion import ReadingIngestionService

    catalog, client = reading
    processed = []

    async def process(self, material_id):
        processed.append(material_id)

    monkeypatch.setattr(ReadingIngestionService, "process_url", process)
    response = client.post("/api/reading/library/links", json={"urls": ["https://example.org/paper"]})
    assert response.status_code == 202
    assert response.json()["material_ids"] == processed
    assert len(processed) == 1
    assert catalog.get_material(processed[0]).status == "queued"
    assert catalog.list_workspaces() == []


def test_reader_contexts_do_not_push_old_topics_out_of_the_library(reading, monkeypatch):
    from deeptutor.multi_user import learning_access
    from deeptutor.services import workspace
    from deeptutor.services.workspace import context

    catalog, client = reading
    topic = catalog.create_workspace("Earlier topic", ["paper"])
    for index in range(100):
        catalog.create_workspace("Document", ["notes"], workspace_id=f"rd_{index}")
    monkeypatch.setattr(learning_access, "current_learning_policy", lambda: None)
    monkeypatch.setattr(context, "current_workspace_id", lambda: "mine")
    monkeypatch.setattr(
        workspace,
        "get_content_workspace_service",
        lambda: SimpleNamespace(list_workspaces=lambda: []),
    )
    rows = client.get("/api/dashboard/learning-library/reading").json()["items"]
    assert [(row["workspace_id"], row["content_workspace_id"]) for row in rows] == [
        (topic.workspace_id, "mine")
    ]
    index = client.get("/api/reading/workspaces/index").json()["collections"]
    assert len(index) == 101
    assert any(row["workspace_id"] == topic.workspace_id for row in index)
