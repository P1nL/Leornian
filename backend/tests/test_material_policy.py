from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from test_material_files import files_setup as files_setup
from test_material_files import pdf_bytes, stored, submitted
from test_material_intake import intake_setup as intake_setup
from test_material_lifecycle import material_setup as material_setup
from test_material_processing_retrieval import prepare
from test_material_processing_retrieval import rag as rag

from leornian.bootstrap.material_intake import MaterialIntakeWorkflow
from leornian.bootstrap.material_research import MaterialResearch
from leornian.bootstrap.material_search import MaterialSearchWorkflow
from leornian.entrypoints.api import create_app
from leornian.modules.knowledge.material_contracts import DocumentPermissionAction
from leornian.modules.knowledge.policy import MaterialPolicies, PolicyPatch
from leornian.modules.knowledge.retrieval import Retrieval, prioritize_literals
from leornian.modules.knowledge.retrieval_contracts import MaterialSearchInput
from leornian.platform.config import Settings
from leornian.platform.model_contracts import ModelProfileInput
from leornian.shared_kernel.errors import BusinessError


def test_stale_autosave_does_not_replace_policy_or_queue_work(database, session, material_setup):
    materials, _, data = material_setup
    version = materials.import_text(session.token, str(uuid4()), data)
    settings = Settings(database_url=database.url)
    with TestClient(create_app(settings)) as client:
        client.headers["Authorization"] = "Bearer " + session.token
        path = "/v1/rag/settings"
        before = client.get(path).json()
        assert before["policy"]["parser"] == "auto"
        assert client.get("/v1/rag/capabilities").json()["effective_retrieval"] == "lexical"
        patch = {"expected_revision": before["revision"], "chunk_size": 900, "ocr": "off"}
        saved = client.patch(path, json=patch)
        assert saved.status_code == 200, saved.text
        assert saved.json()["impact"] == {"reparse_documents": 0, "rebuild_documents": 1}
        assert client.patch(path, json=patch).status_code == 409
        assert client.get(path).json()["policy"]["chunk_size"] == 900
        assert client.get("/v1/rag/status").json()["lexical"] == 0
        assert client.patch(path, json={"expected_revision": 1, "chunk_size": 0}).status_code == 422
        legacy = client.put("/v1/course-material-engines", json={"parser": "builtin"})
        assert legacy.status_code == 200
        assert client.get(path).json()["policy"]["parser"] == "builtin"
        request = {
            "goal_id": str(version.goal_id), "document_id": str(version.document_id),
            "document_revision": version.revision, "expected_revision": 2,
        }
        job = client.post("/v1/rag/index-jobs", json=request)
        assert job.status_code == 202, job.text
        job_id = job.json()["id"]
        assert client.post("/v1/rag/index-jobs", json=request).json()["id"] == job_id
        MaterialIntakeWorkflow(database, settings).execute(job_id)
        assert client.get("/v1/material-jobs/" + job_id).json()["state"] == "ready"
        assert client.get("/v1/rag/status").json()["lexical"] == 1


def test_mixed_pdf_without_services_only_supplies_readable_pages(
    database, session, files_setup, material_setup,
):
    files, intake, demand = files_setup
    upload = stored(files, session, demand, pdf_bytes(["Iteration over a sequence", None]), "pdf")
    job = submitted(files, session, demand, upload)
    intake.execute(job.id)
    intake.execute(job.id)
    done = intake.job(session.token, job.id)
    assert done.state == "ready", done
    assert done.prepared_scope.pages == [1]
    materials, goal, _ = material_setup
    version = materials.version(session.token, done.document_id, 1)
    assert version.processing_state == "partial" and version.pages[1].requires_ocr
    with database.transaction() as db:
        local = MaterialResearch(db)
        selected = local.lookup(session.actor, goal.id, "Iteration")
        assert len(selected) == 1 and selected[0].source_page == 1
        assert local.lookup(session.actor, goal.id, "", refs=[selected[0].ref]) == selected
    materials.revoke(
        session.token, done.document_id, 1,
        DocumentPermissionAction(expected_revision=1, action="revoke"),
    )
    with database.transaction() as db:
        assert MaterialResearch(db).lookup(session.actor, goal.id, "Iteration") == []
        with pytest.raises(BusinessError, match="not allowed"):
            MaterialResearch(db).lookup(session.actor, goal.id, "", refs=[selected[0].ref])


def test_optional_reranker_is_resolved_without_repeating_embedding(session, rag):
    prepare(rag, session)
    rag["configuration"].save_profile(
        session.token, str(uuid4()), ModelProfileInput(
            label="Disabled reranker", connection_id=rag["connection"].id, model="fixture-rerank",
            operation="rerank", roles=["rerank"], enabled=False, allow_private_material=True,
        ),
    )
    searches = MaterialSearchWorkflow(rag["intake"].database, rag["settings"])
    data = MaterialSearchInput(
        demand_id=rag["demand"].id, expected_demand_revision=1, query="中文教材 items",
    )
    job = searches.submit(session.token, str(uuid4()), data)
    before = len(rag["sent"])
    searches.execute(job.id, rag["transport"])
    result = searches.get(session.token, job.id)
    assert result.status == "ready"
    assert searches.selection(session.token, result.selection_id).mode == "hybrid"
    assert [call["model"] for call in rag["sent"][before:]] == ["fixture-embedding"]


@pytest.mark.parametrize("mode", ["auto", "required"])
def test_single_rerank_candidate_respects_policy(database, session, rag, mode):
    prepare(rag, session)
    with database.transaction() as conn:
        policies = MaterialPolicies(conn)
        policies.save(session.actor, PolicyPatch(
            expected_revision=policies.read(session.actor).revision, rerank=mode, rerank_count=1,
        ))
    searches = MaterialSearchWorkflow(database, rag["settings"])
    job = searches.submit(session.token, str(uuid4()), MaterialSearchInput(
        demand_id=rag["demand"].id, expected_demand_revision=1, query="Iteration items",
    ))
    before = len(rag["sent"])
    searches.execute(job.id, rag["transport"])
    assert searches.get(session.token, job.id).status == "ready"
    expected = ["fixture-embedding"]
    if mode == "required":
        expected.append("fixture-rerank")
    assert [wire["model"] for wire in rag["sent"][before:]] == expected


def test_rerank_recovery_uses_frozen_document_order(database, session, rag, monkeypatch):
    from leornian.bootstrap import material_search

    prepare(rag, session)
    searches = MaterialSearchWorkflow(database, rag["settings"])
    job = searches.submit(session.token, str(uuid4()), MaterialSearchInput(
        demand_id=rag["demand"].id, expected_demand_revision=1, query="Iteration items",
    ))
    consume = material_search.consume_material_call

    def stop_after_receipt(*args):
        result, call = consume(*args)
        if call.request["model"] == "fixture-rerank":
            raise InterruptedError
        return result, call

    with monkeypatch.context() as patch:
        patch.setattr(material_search, "consume_material_call", stop_after_receipt)
        with pytest.raises(InterruptedError):
            searches.execute(job.id, rag["transport"])
    expected = rag["sent"][-1]["input"]["documents"]
    assert len(expected) > 1
    with database.transaction() as conn:
        conn.execute(
            "UPDATE knowledge.material_searches SET lease_until=now() WHERE id=%s", (job.id,),
        )
    before = len(rag["sent"])
    candidates = Retrieval.candidates
    monkeypatch.setattr(Retrieval, "candidates", lambda *a, **kw: candidates(*a, **kw)[::-1])
    searches.execute(job.id, rag["transport"])
    ready = searches.get(session.token, job.id)
    assert ready.status == "ready" and len(rag["sent"]) == before
    evidence = searches.selection(session.token, ready.selection_id).evidence
    assert [item.text for item in evidence[:len(expected)]] == expected


def test_exact_section_bodies_and_decimal_literals_retain_stable_order():
    heading = {"section_path": ["甲"], "text": "## 甲"}
    child = {"section_path": ["甲", "乙"], "text": "0.10 + 0.3"}
    body = {"section_path": ["甲"], "text": "0.1 + 0.3"}
    rows = [heading, child, body]
    assert prioritize_literals(rows, "《甲》的内容") == [body, heading, child]
    assert prioritize_literals(rows, "0.1 + 0.3") == [body, heading, child]
    assert prioritize_literals(rows, "甲") == rows
