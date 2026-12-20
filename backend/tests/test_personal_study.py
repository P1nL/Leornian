import base64
import io
from uuid import uuid4
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from test_generated_lessons import execute, lesson_document, request_input
from test_generated_lessons import lesson_setup as lesson_setup
from test_material_files import files_setup as files_setup
from test_material_files import pdf_bytes, stored, submitted
from test_material_intake import intake_setup as intake_setup
from test_material_lifecycle import material_setup as material_setup
from test_node_teaching_pacing import deliver
from test_node_teaching_pacing import node_scene as node_scene
from test_tutor_runtime import setup_tutor as setup_tutor

from leornian.entrypoints.api import create_app
from leornian.modules.knowledge.file_parser import extract_file
from leornian.modules.knowledge.material_contracts import DocumentPermissionAction
from leornian.modules.knowledge.materials import digest
from leornian.platform.config import Settings


@pytest.fixture
def http(database, session):
    with TestClient(create_app(Settings(database_url=database.url))) as client:
        client.headers["Authorization"] = "Bearer " + session.token
        yield client


def test_personal_import_grade_receipt_isolation(http, session, workflow):
    body = {
        "filename": "review.tsv",
        "content_base64": base64.b64encode(
            "题型\t题目\t选项A\t选项B\t选项C\t答案\t标签\n多选\t可迭代的是？\t列表\t整数\t元组\tA,C\t循环".encode()
        ).decode(),
    }
    preview = http.post("/v1/personal-practice/preview", json=body)
    assert preview.status_code == 200, preview.text
    q = preview.json()["questions"][0]
    assert q["question_type"] == "multi_choice" and q["correct_answer"] == "A,C"
    assert http.get("/v1/personal-practice").json() == []
    for _ in range(2):
        assert http.post("/v1/personal-practice/import", json=body).status_code == 200
    root = "/v1/personal-practice/" + q["question_id"]
    wrong = {"answer": "B", "command_id": str(uuid4())}
    receipt = http.post(root + "/answers", json=wrong).json()
    assert receipt["correct"] is False
    assert http.post(root + "/answers", json=wrong).json() == receipt
    assert http.post(root + "/answers", json={**wrong, "answer": "A,C"}).status_code == 409
    assert http.get("/v1/personal-practice/receipts/" + wrong["command_id"]).json() == receipt
    assert http.post(root + "/answers", json={"answer": "C,A", "command_id": str(uuid4())}).json()[
        "correct"
    ]
    assert http.put(root + "/favorite?value=true").status_code == 204
    [row] = http.get("/v1/personal-practice?wrong=true&favorites=true&tag=循环").json()
    assert (row["first_correct"], row["latest_correct"], row["attempts"], row["wrong"]) == (
        False,
        True,
        2,
        1,
    )
    assert http.get("/v1/personal-practice?tag=其他").json() == []
    assert "可迭代的是" in http.get("/v1/personal-practice/anki.tsv").text
    assert {
        x["kind"]: x["total"] for x in http.get("/v1/study-journal?zone=Asia/Shanghai").json()
    } == {"个人练习": 2, "个人错题": 1}
    assert http.get("/v1/personal-practice?source=review.tsv").json()[0]["sources"] == [
        "review.tsv"
    ]
    assert http.get("/v1/personal-practice?source=elsewhere.tsv").json() == []
    http.headers["Authorization"] = "Bearer " + workflow.create_session("Other").token
    assert http.get("/v1/personal-practice").json() == []
    assert http.get("/v1/personal-practice/receipts/" + wrong["command_id"]).status_code == 404


def test_explicit_style_and_note_exports(http):
    assert (
        http.put(
            "/v1/teaching-style/order", json={"expected_revision": 0, "choice": "猜测"}
        ).status_code
        == 422
    )
    for revision, choice in enumerate(["先举例再讲原理", "先讲原理再举例", ""]):
        r = http.put(
            "/v1/teaching-style/order", json={"expected_revision": revision, "choice": choice}
        )
        assert r.status_code == 200, r.text
    assert len(http.get("/v1/teaching-style?history=true").json()) == 3
    assert http.get("/v1/teaching-style/debug-trace").json() == []
    note = "/v1/study-notes/" + str(uuid4())
    d = {"expected_revision": 0, "title": "实验一", "body": "## 条件\n\n```python\nprint(2)\n```"}
    assert http.put(note, json=d).json()["revision"] == 1
    assert http.put(note, json={**d, "title": "旧窗口"}).status_code == 409
    with ZipFile(io.BytesIO(http.get(note + "/report.docx").content)) as archive:
        assert "实验一" in archive.read("word/document.xml").decode()
    assert http.get(note + "/report.md").text == "# 实验一\n\n" + d["body"]
    assert "BEGIN:VCALENDAR" in http.get("/v1/study-calendar.ics").text

    r = http.post(
        note + "/proposals",
        json={
            "id": str(uuid4()),
            "base_revision": 1,
            "start_offset": 3,
            "before_text": "条件",
            "after_text": "分支条件",
        },
    )
    assert r.status_code == 200, r.text
    accepted = http.put(note + "/proposals/" + r.json()["id"] + "?accept=true").json()
    assert accepted["revision"] == 2 and "## 分支条件" in accepted["body"]
    data = {
        "id": str(uuid4()),
        "title": "代码练习",
        "starts_local": "2027-03-07T09:00:00",
        "zone": "America/New_York",
        "occurrences": 2,
    }
    assert http.post("/v1/study-schedule", json=data).status_code == 200
    exported = http.get("/v1/study-calendar.ics").text
    assert "20270307T140000Z" in exported and "20270314T130000Z" in exported
    assert http.delete("/v1/study-schedule/" + data["id"]).status_code == 204


def test_reader_requires_exact_original_and_live_permission(http, session, material_setup):
    service, _, source = material_setup
    doc = service.import_text(
        session.token,
        str(uuid4()),
        source.model_copy(update={"text": "# Test\n\n🙂 重复 如果 a <= b；重复 如果 a < b。"}),
    )
    block = service.blocks(session.token, doc.document_id, 1, "teaching").blocks[1]
    s = block.text.index("<=") + block.ref.span.start
    ref = {
        **block.ref.model_dump(mode="json"),
        "span": {"start": s, "end": s + 2},
        "content_digest": digest("<="),
    }
    assert http.post("/v1/material-reader/resolve", json=ref).json()["text"] == "<="
    assert (
        http.post(
            "/v1/material-reader/resolve", json={**ref, "content_digest": digest("<")}
        ).status_code
        == 409
    )
    mark = {"id": str(uuid4()), "locator": ref}
    assert http.put("/v1/material-reader/marks", json=mark).status_code == 200
    params = {"document_id": str(doc.document_id), "revision": 1}
    assert http.get("/v1/material-reader/marks", params=params).json() == [mark]
    assert http.get("/v1/material-reader/outline", params=params).json()[0]["section_path"] == [
        "Test"
    ]
    service.revoke(
        session.token,
        doc.document_id,
        1,
        DocumentPermissionAction(action="revoke", expected_revision=1),
    )
    for path in ("marks", "outline"):
        assert http.get("/v1/material-reader/" + path, params=params).status_code >= 400
    assert http.post("/v1/material-reader/resolve", json=ref).status_code >= 400


def test_workbook_and_pdf_reader_through_file_intake(
    files_setup, material_setup, database, session
):
    from openpyxl import Workbook

    files, intake, demand = files_setup
    wb = Workbook()
    wb.active.title = "Table"
    wb.active.append(["v", "=2+2"])
    stream = io.BytesIO()
    wb.save(stream)
    for kind, raw in [("xlsx", stream.getvalue()), ("pdf", pdf_bytes(["example"]))]:
        up = stored(files, session, demand, raw, kind)
        job = submitted(files, session, demand, up)
        intake.execute(job.id)
        doc_id = intake.job(session.token, job.id).document_id
        assert doc_id is not None
        materials = material_setup[0]
        page = materials.blocks(session.token, doc_id, 1, "teaching")
        if kind == "xlsx":
            assert page.document.pages[0].original_part == "Table" and "=2+2" in page.blocks[0].text
        else:
            with TestClient(create_app(files.settings)) as client:
                route = f"/v1/material-reader/{doc_id}/1/pages/1.png"
                client.headers["Authorization"] = "Bearer " + session.token
                res = client.get(route)
                assert res.status_code == 200 and res.content.startswith(b"\x89PNG"), (
                    res.text[:200] if not res.is_success else ""
                )
                materials.revoke(
                    session.token,
                    doc_id,
                    1,
                    DocumentPermissionAction(action="revoke", expected_revision=1),
                )
                assert client.get(route).status_code != 200


def test_personal_steps_feedback_and_note_sources(
    http, database, session, material_setup, workflow
):
    from leornian.modules.identity.application import Identity
    from leornian.modules.identity.infrastructure import PgIdentityStore
    from leornian.modules.tutor.infrastructure import PgTutorStore

    with database.transaction() as db:
        actor = Identity(PgIdentityStore(db)).authenticate(session.token)
        c = PgTutorStore(db).conversation(actor, material_setup[1].id)
        turn = uuid4()
        db.execute(
            "INSERT INTO tutor.turns(id,conversation_id,idempotency_key,user_text,assistant_text,"
            "completed_at,purpose) VALUES (%s,%s,%s,'How?','Compare the index.',now(),'teaching')",
            (turn, c.id, str(uuid4())),
        )
    root = f"/v1/conversations/{c.id}"
    entry = {
        "id": str(uuid4()),
        "kind": "replan",
        "question": "Where?",
        "detail": "Print the index",
    }
    assert http.post(root + "/solve-steps", json=entry).json() == entry
    assert http.get(root + "/solve-steps").json() == [entry]
    task = {"id": str(uuid4()), "text": "Inspect the input", "done": False, "expected_revision": 0}
    assert http.put(root + "/my-tasks", json=task).json()["revision"] == 1
    assert http.put(root + "/my-tasks", json={**task, "done": True}).status_code == 409
    assert http.put(
        "/v1/teaching-feedback", json={"turn_id": str(turn), "value": "helped"}
    ).is_success
    assert http.get("/v1/teaching-style").json() == []
    assert http.get(root + "/usage").json() == []
    assert http.get("/v1/study-note-sources").json()[0]["turn_id"] == str(turn)
    note = "/v1/study-notes/" + str(uuid4())
    assert http.put(note, json={"title": "Test", "body": "old", "expected_revision": 0}).is_success
    prop = {
        "id": str(uuid4()),
        "before_text": "old",
        "after_text": "invented",
        "source_turn_id": str(turn),
        "base_revision": 1,
        "start_offset": 0,
    }
    assert not http.post(note + "/proposals", json=prop).is_success
    prop["after_text"] = "Compare the index."
    assert http.post(note + "/proposals", json=prop).is_success
    assert http.put(note + "/proposals/" + prop["id"] + "?accept=false").json()["body"] == "old"
    assert "Compare the index." in http.get(root + "/transcript.md").text
    http.headers["Authorization"] = "Bearer " + workflow.create_session("Other").token
    assert http.get("/v1/study-note-sources").json() == []
    assert http.get(root + "/my-tasks").status_code == 404


def package(parts):
    raw = io.BytesIO()
    with ZipFile(raw, "w") as z:
        for name, text in parts.items():
            z.writestr(name, text)
    return raw.getvalue()


def test_selected_source_reaches_original_teaching_turn_and_expires(node_scene, database, session):
    import json

    from leornian.bootstrap.material_intake import MaterialIntakeWorkflow
    from leornian.bootstrap.materials import MaterialWorkflow
    from leornian.modules.knowledge.material_contracts import TextMaterialImport

    client, root, focus, conv, _, settings = node_scene
    materials = MaterialWorkflow(database)
    doc = materials.import_text(
        session.token,
        str(uuid4()),
        TextMaterialImport(
            goal_id=conv.goal_id,
            title="Lookup",
            source_url="https://example.org/manual",
            text="HIDDEN_OUTSIDE (code <= cap) tail",
            authorized_use=True,
            purposes=["teaching"],
        ),
    )
    block = materials.blocks(session.token, doc.document_id, 1, "teaching").blocks[0]
    quote = "code <= cap"
    start = block.text.index(quote)
    locator = {
        **block.ref.model_dump(mode="json"),
        "span": {"start": start, "end": start + len(quote)},
        "content_digest": digest(quote),
    }
    request = {
        "text": "这里为什么用这个比较？",
        "focus": focus,
        "node_pacing": True,
        "teaching_session_revision": client.get(root).json()["revision"],
        "selected_passage": locator,
    }
    route = f"/v1/conversations/{conv.id}/turns"
    assert (
        client.post(
            route,
            json={**request, "selected_passage": {**locator, "content_digest": digest("<")}},
            headers={"Idempotency-Key": str(uuid4())},
        ).status_code
        == 409
    )
    accepted = client.post(route, json=request, headers={"Idempotency-Key": str(uuid4())})
    assert accepted.status_code == 202, accepted.text
    public = accepted.json()
    messages = deliver(node_scene, session, public, "这里也包含相等的情况。", "wait_for_reply")
    sent = json.dumps(messages, ensure_ascii=False)
    assert quote in sent and "HIDDEN_OUTSIDE" not in sent
    with database.transaction() as db:
        db.execute(
            "UPDATE knowledge.document_permissions SET retain_until=now()-interval '1 second' "
            "WHERE document_id=%s",
            (doc.document_id,),
        )
    MaterialIntakeWorkflow(database, settings).expire_retained_inputs()
    with database.transaction() as db:
        calls = db.execute(
            "SELECT request,response_body,status FROM runtime.external_calls WHERE run_id=%s",
            (public["run_id"],),
        ).fetchall()
        task = db.execute(
            "SELECT author_messages,context_manifest FROM tutor.delivery_tasks WHERE run_id=%s",
            (public["run_id"],),
        ).fetchone()
    assert calls and all(
        c["request"].get("content_purged") and c["response_body"] is None for c in calls
    )
    assert task["author_messages"] == [] and task["context_manifest"] == {}
    assert client.get(f"/v1/conversations/{conv.id}/transcript.md").status_code != 200


def test_handout_reads_published_version_and_rechecks_sources(
    http, session, lesson_setup, database
):
    tutor, settings, plan, source, _, _ = lesson_setup
    tutor.confirm_plan(session.token, plan.id, 1)
    job = tutor.submit_lesson(session.token, plan.id, str(uuid4()), request_input())
    url = f"/v1/plans/{plan.id}/handout/1.md"
    assert http.get(url).status_code == 404
    execute(tutor, settings, job.run_id, lesson_document(source))
    r = http.get(url)
    assert r.is_success and "    print(path)" in r.text and source.source_url in r.text
    with database.transaction() as db:
        db.execute(
            "UPDATE knowledge.sources SET valid_until=now()-interval '1 second' WHERE id=%s",
            (source.id,),
        )
    assert http.get(url).status_code != 200


def test_git_updates_own_fixed_versions_and_linked_upload_is_repeatable(
    http,
    material_setup,
    monkeypatch,
    tmp_path,
):
    from types import SimpleNamespace

    from leornian.entrypoints import git_materials
    from leornian.entrypoints.linked_materials import submit

    _, goal, _ = material_setup
    one, two = "a" * 40, "b" * 40

    def objects(_root, *args):
        if args[0] == "remote":
            return b"https://github.com/example/manual"
        if args[0] == "ls-tree":
            obj = "1" if one in args else "2"
            return f"100644 blob {obj} 9\tdocs/page.md\0".encode()
        return b"# Fixed " + args[-1].encode()

    monkeypatch.setattr(git_materials, "git", objects)
    args = SimpleNamespace(
        checkout=tmp_path,
        commit=one,
        folder="docs",
        api="http://127.0.0.1:8088",
        goal=goal.id,
        purpose=["reference", "teaching"],
        apply=True,
    )
    git_materials.run(args, api_client=http)
    git_materials.run(args, api_client=http)
    [original] = http.get(f"/v1/goals/{goal.id}/materials").json()
    args.commit = two
    git_materials.run(args, api_client=http)
    [new] = http.get(f"/v1/goals/{goal.id}/materials").json()
    assert original["document_id"] == new["document_id"] and (
        original["revision"],
        new["revision"],
    ) == (1, 2)
    assert one in original["source_url"] and two in new["source_url"]
    before = http.get(
        f"/v1/documents/{new['document_id']}/versions/1/blocks?purpose=teaching"
    ).json()
    assert before["blocks"][0]["text"].endswith("1")
    args.source_url = args.use_until = args.retain_until = None
    x = submit(http, args, b"  if ok:\n    print(2)\n", "text", "Offline note")
    assert x["id"] == submit(http, args, b"  if ok:\n    print(2)\n", "text", "Offline note")["id"]


def test_provider_stream_reference_survives_lost_result_without_advancing_call(
    http,
    lesson_setup,
    database,
    workflow,
):
    from leornian.agent_runtime.repository import Runs

    conv = lesson_setup[4]
    with database.transaction() as db:
        call = db.execute(
            "SELECT c.id,c.run_id FROM runtime.external_calls c JOIN runtime.runs r "
            "ON c.run_id=r.id WHERE r.scope_id=%s ORDER BY c.created_at LIMIT 1",
            (conv.id,),
        ).fetchone()
        db.execute(
            "UPDATE runtime.external_calls SET status='dispatching',response_body=NULL,"
            "endpoint='https://api.openai.com/v1/chat/completions',context_manifest="
            """'{"model_binding":{"operation":"chat"}}'::jsonb WHERE id=%s""",
            (call["id"],),
        )
        Runs(db).observe_completion(call["run_id"], call["id"], "chatcmpl-from-stream")
        Runs(db).mark_unknown(call["run_id"])
    route = f"/v1/call-receipts/{call['id']}"
    r = http.get(route)
    assert (
        r.is_success and r.json()["status"] == "unknown" and r.json()["provider_lookup_available"]
    )
    assert "chatcmpl-from-stream" not in r.text
    http.headers["Authorization"] = "Bearer " + workflow.create_session("Other").token
    assert http.get(route + "/provider-status").status_code == 404


def test_epub_spine_and_pptx_reordered_source_parts():
    epub = package(
        {
            "mimetype": "application/epub+zip",
            "META-INF/container.xml": (
                '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                '<rootfiles><rootfile full-path="book.opf"/></rootfiles></container>'
            ),
            "book.opf": (
                '<package xmlns="http://www.idpf.org/2007/opf"><manifest>'
                '<item id="one" href="one.xhtml" media-type="application/xhtml+xml"/>'
                '<item id="two" href="two.xhtml" media-type="application/xhtml+xml"/>'
                '</manifest><spine><itemref idref="two"/><itemref idref="one"/></spine></package>'
            ),
            "one.xhtml": "<html><body><h1>End</h1></body></html>",
            "two.xhtml": "<html><body><h1>Start</h1><pre>if ok:\n    next_step()</pre>"
            "</body></html>",
        }
    )
    book = extract_file(epub, "epub")
    assert [p["original_part"] for p in book["pages"]] == ["two.xhtml", "one.xhtml"]
    assert any("    next_step()" in b["text"] for b in book["blocks"])
    ns = "http://schemas.openxmlformats.org"
    rel = ns + "/officeDocument/2006/relationships"
    slides = {
        "ppt/presentation.xml": (
            f'<p:presentation xmlns:p="{ns}/presentationml/2006/main" xmlns:r="{rel}">'
            '<p:sldIdLst><p:sldId r:id="b"/><p:sldId r:id="a"/></p:sldIdLst></p:presentation>'
        ),
        "ppt/_rels/presentation.xml.rels": (
            f'<Relationships xmlns="{ns}/package/2006/relationships">'
            f'<Relationship Id="b" Type="{rel}/slide" Target="slides/slide2.xml"/>'
            f'<Relationship Id="a" Type="{rel}/slide" Target="slides/slide1.xml"/></Relationships>'
        ),
    }
    for n in (1, 2):
        slides[f"ppt/slides/slide{n}.xml"] = (
            f'<p:sld xmlns:p="{ns}/presentationml/2006/main" xmlns:a="{ns}/drawingml/2006/main">'
            f"<a:p><a:r><a:t>Slide {n}</a:t></a:r></a:p></p:sld>"
        )
    result = extract_file(package(slides), "pptx")
    assert [b["text"] for b in result["blocks"]] == ["Slide 2", "Slide 1"]
