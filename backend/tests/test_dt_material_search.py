"""One workspace catalog, local HTTP search engines, isolated course DB. No paid calls."""

import json
import threading
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from test_deeptutor_browser import workspace_home as workspace_home
from test_material_lifecycle import material_setup as material_setup
from test_material_processing_retrieval import rag as rag
from test_material_sources_and_goals import source_case as source_case
from test_material_web import setup_search

from leornian.agent_runtime.call_diagnostics import DeliveryUnknown
from leornian.agent_runtime.repository import Runs
from leornian.bootstrap.material_sources import MaterialSourceWorkflow
from leornian.bootstrap.material_web import MaterialWebWorkflow
from leornian.bootstrap.model_configuration import ModelConfigurationWorkflow
from leornian.entrypoints.api import create_app
from leornian.modules.identity.application import Identity
from leornian.modules.knowledge.source_acquisition import MaterialSources
from leornian.platform.material_search_configuration import MaterialSearchConfiguration
from leornian.platform.workspace_search import WorkspaceSearch
from leornian.shared_kernel.errors import BusinessError

URL = "https://source.invalid/approved/iteration"


@pytest.fixture
def search_service(workspace_home, session, tmp_path, source_case):
    file = tmp_path / "identity.json"
    file.write_text(json.dumps({"actor": str(session.actor.id)}))
    api = TestClient(
        create_app(
            replace(
                source_case[1],
                workspace_home=str(workspace_home),
                workspace_owner_file=str(file),
            )
        )
    )
    api.headers["X-Leornian-Workspace"] = (workspace_home / ".course-bridge-key").read_text()
    calls = []
    behavior = {"status": 200}

    class Engine(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def respond(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            calls.append((self.command, self.path, json.loads(body) if body else None))
            self.send_response(behavior["status"])
            if behavior["status"] == 307:
                self.send_header("Location", "/unexpected")
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(
                json.dumps(
                    {
                        "answer": "unverified search answer",
                        "results": [
                            {"url": URL, "title": "Iteration"},
                            {"url": "https://source.invalid/outside", "title": "Outside prefix"},
                            {"url": "https://else.invalid/page", "title": "Wrong domain"},
                        ],
                    }
                ).encode()
            )

        do_GET = do_POST = respond

    with ThreadingHTTPServer(("127.0.0.1", 0), Engine) as httpd:
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        engine = f"http://127.0.0.1:{httpd.server_port}"
        catalog_path = "/api/settings/catalog"
        catalog = api.get(catalog_path).raise_for_status().json()["catalog"]
        catalog["connections"] = [
            {
                "id": "account-" + provider,
                "name": provider,
                "provider": provider,
                "source_service": "search",
                "api_key": "test-search-provider" if i == 0 else "",
                "base_url": engine + ("/search" if i == 0 else ""),
            }
            for i, provider in enumerate(("tavily", "searxng"))
        ]

        def select(provider=None):
            service = catalog["services"]["search"]
            service["profiles"] = [
                {
                    "id": "profile-" + name,
                    "name": name,
                    "provider": name,
                    "models": [],
                    "provider_ref": {"connection_id": "account-" + name},
                }
                for name in ("tavily", "searxng")
                if provider
            ]
            service["active_profile_id"] = "profile-" + provider if provider else None
            api.put(catalog_path, json={"catalog": catalog}).raise_for_status()

        try:
            yield file, calls, behavior, select
        finally:
            api.close()
            httpd.shutdown()
            thread.join(2)


def course(database, session, source_case, file):
    workflow, settings, source, key = source_case
    settings = replace(
        settings,
        workspace_home=str(file.parent / "workspace"),
        workspace_owner_file=str(file),
    )
    case = workflow, settings, source, key
    return setup_search(database, session, case, legacy=False)


def journal(database, discovery):
    with database.transaction() as db:
        row = db.execute(
            "SELECT id FROM knowledge.material_web_requests WHERE discovery_id=%s", (discovery.id,)
        ).fetchone()
        return row["id"], Runs(db).operation(row["id"])


def test_default_tavily_finds_candidate_then_course_reads_authorized_original(
    database,
    session,
    source_case,
    search_service,
    workflow,
):
    file, calls, _, select = search_service
    select()
    settings = replace(source_case[1], workspace_owner_file=str(file))
    with database.transaction() as db:
        assert (
            MaterialSearchConfiguration(db, settings).search_binding(session.actor, required=False)
            is None
        )
    select("tavily")
    settings, source, _, discovery, _ = course(database, session, source_case, file)
    assert (
        "material-web-search.v1"
        not in ModelConfigurationWorkflow(database, settings)
        .configuration(session.token)
        .capabilities
    )
    other = workflow.create_session("Unrelated learner")
    assert WorkspaceSearch.for_actor(settings, other.actor) is None
    with database.transaction() as db:
        assert not MaterialSearchConfiguration(db, settings).get(session.actor).credential_present
    web = MaterialWebWorkflow(database, settings)
    web.advance_search(discovery.id)
    web.advance_search(discovery.id)
    [(method, path, wire)] = calls
    assert (method, path) == ("POST", "/search") and wire["api_key"] == "test-search-provider"
    assert wire["include_domains"] == ["source.invalid"] and not wire["include_answer"]
    op, call = journal(database, discovery)
    assert call.context_manifest["configuration"]["provider"] == "tavily"
    assert "test-search-provider" not in call.model_dump_json()
    assert "unverified search answer" not in call.response_body
    with database.transaction() as db:
        children = db.execute(
            "SELECT * FROM knowledge.material_source_resources WHERE source_id=%s AND depth>0",
            (source.id,),
        ).fetchall()
        assert [(v["url"], v["acquisition_provider"]) for v in children] == [(URL, "direct")]
        observation = MaterialSources(db).schedule(
            session.actor,
            source.id,
            Identity.digest(session.token),
            str(uuid4()),
            resource_id=children[0]["id"],
        )
    source_workflow = MaterialSourceWorkflow(database, settings)
    reads = []

    def original(request):
        reads.append((request.method, request.headers["host"], request.url.path))
        return httpx.Response(
            200,
            headers={"Content-Type": "text/html"},
            stream=httpx.ByteStream(
                b"<main><h1>Iteration</h1><p>A loop visits items.</p></main>",
            ),
        )

    source_workflow.execute(observation.id, httpx.MockTransport(original))
    assert reads == [("GET", "source.invalid", "/approved/iteration")]
    assert source_workflow.observation(session.token, observation.id).upload_id
    bridge = WorkspaceSearch.for_actor(settings, session.actor)
    assert bridge.receipt(op).http_status == 200
    registration = json.loads(file.read_text())
    file.write_text(json.dumps({**registration, "actor": str(other.actor.id)}))
    assert bridge.binding() is None and bridge.receipt(op) is None
    assert len(calls) == 1


def test_switch_uses_new_engine_only_for_new_work_and_unknown_never_falls_back(
    database,
    session,
    source_case,
    search_service,
):
    file, calls, behavior, select = search_service
    select("tavily")
    settings, _, _, stale, _ = course(database, session, source_case, file)
    web = MaterialWebWorkflow(database, settings)
    select("searxng")
    with pytest.raises(BusinessError) as changed:
        web.advance_search(stale.id)
    assert changed.value.code == "dt_search_changed" and calls == []
    _, _, _, discovery, _ = course(database, session, source_case, file)
    behavior["status"] = 503
    for _ in range(2):
        with pytest.raises(BusinessError) as unknown:
            web.advance_search(discovery.id)
        assert unknown.value.code == "external_result_unknown"
        select("tavily")
    op, call = journal(database, discovery)
    assert call.status == "unknown"
    assert call.context_manifest["configuration"]["provider"] == "searxng"
    assert [v[0] for v in calls] == ["GET"]
    assert WorkspaceSearch.for_actor(settings, session.actor).receipt(op) is None


def test_unrecorded_workspace_reply_recovers_original_receipt_without_second_provider_request(
    database,
    session,
    source_case,
    search_service,
    monkeypatch,
):
    file, calls, _, select = search_service
    select("searxng")
    settings, _, _, discovery, _ = course(database, session, source_case, file)
    web = MaterialWebWorkflow(database, settings)
    receipt = WorkspaceSearch.receipt

    def drop_reply(self, operation, binding=None, request=None):
        result = receipt(self, operation, binding, request)
        if request is not None:
            raise DeliveryUnknown("lost original workspace reply")
        return result

    monkeypatch.setattr(WorkspaceSearch, "receipt", drop_reply)
    with pytest.raises(BusinessError, match="结果未知"):
        web.advance_search(discovery.id)
    select("tavily")
    web.advance_search(discovery.id)
    _, call = journal(database, discovery)
    assert call.applied and call.status == "result_recorded"
    assert len(calls) == 1 and calls[0][0] == "GET" and "site" in calls[0][1]


def test_provider_refusal_is_known_and_paid_redirect_is_not_followed(
    database,
    session,
    source_case,
    search_service,
):
    file, calls, behavior, select = search_service
    select("tavily")
    for status in (401, 307):
        behavior["status"] = status
        settings, _, _, discovery, _ = course(database, session, source_case, file)
        web = MaterialWebWorkflow(database, settings)
        if status == 401:
            web.advance_search(discovery.id)
            _, call = journal(database, discovery)
            assert call.status == "failed_known" and call.http_status == 401
        else:
            with pytest.raises(BusinessError, match="结果未知"):
                web.advance_search(discovery.id)
    assert [(method, path) for method, path, _ in calls] == [("POST", "/search")] * 2
