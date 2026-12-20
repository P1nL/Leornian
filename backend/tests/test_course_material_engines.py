import io
from uuid import uuid4

import pymupdf
import pytest
from docx import Document
from fastapi.testclient import TestClient
from pptx import Presentation
from test_material_files import upload_request
from test_material_lifecycle import material_setup as material_setup

from leornian.bootstrap.material_files import MaterialFilesWorkflow
from leornian.bootstrap.material_intake import MaterialIntakeWorkflow
from leornian.bootstrap.material_search import MaterialSearchWorkflow
from leornian.entrypoints.api import create_app
from leornian.modules.knowledge.file_parser import extract_file
from leornian.modules.knowledge.intake_contracts import MaterialDemandInput, MaterialTextJobInput
from leornian.modules.knowledge.pdf_chapters import apply_layout_chapters
from leornian.modules.knowledge.retrieval_contracts import MaterialSearchInput
from leornian.platform.config import Settings

BODY = "Dictionaries retain a value that is associated with a key when it is inserted."


def layout_pdf(*, bookmarks=False):
    with pymupdf.open() as doc:
        for number in range(1, 5):
            page = doc.new_page()
            if number == 1:
                page.insert_text((50, 104), "Chapter 1 Keys", fontsize=25, fontname="hebo")
            elif number == 4:
                page.insert_text((55, 464), "1.1 Read a value", fontsize=17, fontname="hebo")
            page.insert_text((55, 146), BODY, fontsize=11)
            page.insert_text((55, 174), "answer = values['name']", fontsize=12, fontname="cour")
            page.insert_text((55, 217), "Use the associated value in the next expression.")
            page.insert_text((55, 37), "Developer Manual", fontsize=27, fontname="hebo")
        if bookmarks:
            doc.set_toc([[1, "Actual bookmark", 1], [2, "Lookup", 4]])
        return doc.tobytes()


def test_pdf_headings_follow_only_original_adjacent_pages_and_defer_to_bookmarks():
    content = layout_pdf()
    first = extract_file(content, "pdf-range:1:1")
    next_page = extract_file(content, "pdf-range:2:2")
    last = extract_file(content, "pdf-range:4:4")
    joined = apply_layout_chapters(first["blocks"] + next_page["blocks"] + last["blocks"])
    assert [(r["source_page"], r["text"].strip()) for r in joined if r["kind"] == "heading"] == [
        (1, "Chapter 1 Keys"), (4, "1.1 Read a value"),
    ]
    assert {tuple(r["section_path"]) for r in joined if r["source_page"] == 2} == {
        ("Chapter 1 Keys",),
    }
    assert all("Chapter 1 Keys" not in r["section_path"] for r in joined if r["source_page"] == 4)
    booked = extract_file(layout_pdf(bookmarks=True), "pdf-range:1:4")
    assert all(r["section_path"][0] == "Actual bookmark" for r in booked["blocks"])
    assert all(not r.get("layout_heading_level") for r in booked["blocks"])


@pytest.mark.parametrize("parser", ["pymupdf4llm", "liteparse", "docling"])
def test_local_pdf_parsers_preserve_real_page_numbers(parser):
    parsed = extract_file(layout_pdf(), f"engine:{parser}:pdf:2:4")
    assert parsed["parser_version"].startswith(parser + "-")
    assert [p["number"] for p in parsed["pages"]] == [2, 3, 4]
    assert {b["source_page"] for b in parsed["blocks"] if "Dictionaries retain" in b["text"]} == {
        2, 3, 4,
    }


def test_two_up_pdf_with_embedded_page_forms_does_not_require_ocr():
    with pymupdf.open(stream=layout_pdf(), filetype="pdf") as source, pymupdf.open() as spread:
        page = spread.new_page(width=1200, height=842)
        page.show_pdf_page(pymupdf.Rect(0, 0, 595, 842), source, 0)
        page.show_pdf_page(pymupdf.Rect(600, 0, 1195, 842), source, 3)
        parsed = extract_file(spread.tobytes(), "engine:auto:pdf:1:1::1:1")
    assert not parsed["pages"][0]["requires_ocr"]
    assert parsed["text"].index("Chapter 1 Keys") < parsed["text"].index("Read a value")
    assert {row["source_page"] for row in parsed["blocks"]} == {1}


def test_automatic_fallback_only_revisits_the_failed_page(monkeypatch):
    from leornian.modules.knowledge import course_parsers

    calls = []

    def parse(content, parser, start, end):
        calls.append((parser, start, end))
        return {
            n: "" if parser == "pymupdf4llm" and n == 3 else f"{parser} page {n}\n{BODY * 3}"
            for n in range(start, end + 1)
        }

    monkeypatch.setattr(course_parsers, "_pdf_text", parse)
    parsed = course_parsers.automatic_pdf(layout_pdf(), 1, 4, [], True, True)
    assert calls == [("pymupdf4llm", 1, 4), ("liteparse", 3, 3)]
    assert "liteparse page 3" in parsed["text"] and "pymupdf4llm page 4" in parsed["text"]
    assert all(parsed["text"][b["start"]:b["end"]] == b["text"] for b in parsed["blocks"])


def test_math_page_rejects_lost_radical_and_keeps_figure_anchor(monkeypatch):
    from leornian.modules.knowledge import course_parsers
    from leornian.modules.knowledge.pdf_chapters import figure_regions

    original = "Figure 7: A curve\n\nh = √(x² + y²)"
    data = {
        "blocks": [{"source_page": 4, "text": original, "section_path": []}],
        "pages": [{"number": 4, "requires_ocr": False}], "issues": [],
    }
    monkeypatch.setattr(course_parsers, "_pdf", lambda *_: data)

    def parse(content, parser, start, end):
        if parser == "docling":
            return {4: original.replace("√", "")}
        return {4: original.replace("√(x² + y²)", r"$\sqrt{x^2 + y^2}$")}

    monkeypatch.setattr(course_parsers, "_pdf_text", parse)
    parsed = course_parsers.automatic_pdf(b"", 4, 4, ["docling"], True, True)
    assert r"\sqrt{x^2 + y^2}" in parsed["text"]
    caption, = figure_regions(parsed["blocks"])
    block = parsed["blocks"][caption["after_block"]]
    assert block["source_page"] == 4 and caption["label"] == "Figure 7: A curve"


def office_fixture(fmt):
    output = io.BytesIO()
    if fmt == "docx":
        doc = Document()
        doc.add_heading("Dictionary keys", level=1)
        doc.add_paragraph(BODY)
        doc.save(output)
    else:
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = "Dictionary keys"
        slide.placeholders[1].text = BODY
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = "Lists"
        slide.placeholders[1].text = "Use insertion order."
        deck.save(output)
    return output.getvalue()


@pytest.mark.parametrize("parser,fmt", [
    ("markitdown", "docx"), ("docling", "docx"), ("docling", "pptx"),
])
def test_local_office_parsers_keep_original_part_identity(parser, fmt):
    parsed = extract_file(office_fixture(fmt), f"engine:{parser}:{fmt}")
    assert parsed["parser_version"].startswith(parser + "-")
    excerpt = next(row for row in parsed["blocks"] if BODY in row["text"])
    page = next(page for page in parsed["pages"] if page["number"] == excerpt["source_page"])
    assert page["original_part"].startswith("word/" if fmt == "docx" else "ppt/slides/slide1.")
    if fmt == "pptx":
        assert any(
            r["source_page"] == 2 and "insertion order" in r["text"] for r in parsed["blocks"]
        )


def test_ranked_course_searches_freeze_engine_and_publish_owned_exact_sources(
    database, session, material_setup, workflow, tmp_path,
):
    _, goal, text = material_setup
    settings = Settings(database_url=database.url, material_storage_dir=str(tmp_path))
    intake = MaterialIntakeWorkflow(database, settings)
    files = MaterialFilesWorkflow(database, settings)
    demand = intake.create_demand(session.token, str(uuid4()), MaterialDemandInput(
        goal_id=goal.id, purpose="teaching", required_facets=["Iteration"], index_mode="lexical",
    ))
    upload_demand = intake.create_demand(session.token, str(uuid4()), MaterialDemandInput(
        goal_id=goal.id, purpose="teaching", required_facets=["Keys"], index_mode="lexical",
    ))
    job = intake.submit_text(
        session.token, demand.id, str(uuid4()),
        MaterialTextJobInput(expected_demand_revision=demand.revision, material=text),
    )
    for _ in range(10):
        intake.execute(job.id)
        prepared = intake.job(session.token, job.id)
        if prepared.state == "ready":
            break
    assert prepared.state == "ready", prepared
    data = MaterialSearchInput(
        demand_id=demand.id, expected_demand_revision=demand.revision,
        query="Iteration", mode="lexical",
    )
    searches = MaterialSearchWorkflow(database, settings)
    upload_data = upload_request(upload_demand, layout_pdf(), "pdf")
    upload_key = str(uuid4())
    with TestClient(create_app(settings)) as client:
        client.headers["Authorization"] = "Bearer " + session.token
        path = "/v1/course-material-engines"
        result = client.put(path, json={"parser": "liteparse", "retriever": "native"})
        assert result.status_code == 200, result.text
        upload = files.reserve(session.token, upload_demand.id, upload_key, upload_data)
        keys, saved = {}, {}
        for name in ("llamaindex", "pageindex", "graphrag", "lightrag"):
            res = client.put(path, json={"parser": "builtin", "retriever": name})
            assert res.status_code == 200, res.text
            keys[name] = str(uuid4())
            saved[name] = searches.submit(session.token, keys[name], data)
        assert len({search.id for search in saved.values()}) == 4
        replayed = files.reserve(session.token, upload_demand.id, upload_key, upload_data)
        assert replayed.id == upload.id
        switched = files.reserve(session.token, upload_demand.id, str(uuid4()), upload_data)
        assert switched.id != upload.id
        other = workflow.create_session("Other course engine learner")
        view = client.get(path, headers={"Authorization": "Bearer " + other.token}).json()
        assert (view["parser"], view["retriever"]) == ("builtin", "native")
    for name, item in saved.items():
        assert searches.submit(session.token, keys[name], data).id == item.id
        searches.execute(item.id)
        receipt = searches.get(session.token, item.id)
        assert receipt.status == "ready", (name, receipt)
        selection = searches.selection(session.token, receipt.selection_id)
        assert selection.evidence and {
            (e.ref.document_id, e.ref.document_revision) for e in selection.evidence
        } == {(prepared.document_id, prepared.document_revision)}
        assert all("iteration" in e.text.lower() for e in selection.evidence if name == "graphrag")
        with database.transaction() as db:
            assert db.execute(
                "SELECT scope->>'retrieval_engine' AS engine "
                "FROM knowledge.material_selections WHERE id=%s", (selection.id,),
            ).fetchone()["engine"] == name
