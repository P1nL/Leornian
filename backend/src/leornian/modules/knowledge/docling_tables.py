"""Optional local table reconstruction for identified pages that lost their grid."""

import io
import os
import re
from collections import Counter, defaultdict
from importlib.metadata import version
from importlib.util import find_spec
from pathlib import Path

from leornian.shared_kernel.errors import BusinessError

HERON = "docling-project--docling-layout-heron"
TABLEFORMER = "docling-project--docling-models/model_artifacts/tableformer/accurate"
FILES = (
    f"{HERON}/config.json", f"{HERON}/preprocessor_config.json", f"{HERON}/model.safetensors",
    f"{TABLEFORMER}/tm_config.json", f"{TABLEFORMER}/tableformer_accurate.safetensors",
)
CAPTION = re.compile(r"^(?:Table\s+\d+[.:]|表\s*\d+[\s.：:])", re.IGNORECASE)
MAX_PAGES = 4


def installation():
    folder = os.environ.get("LEORNIAN_DOCLING_ARTIFACTS")
    if not folder:
        return "disabled", None, 0
    root = Path(folder)
    if not root.is_absolute() or not all((root / f).is_file() for f in FILES):
        return "missing_weights", None, 0
    modules = ("docling", "docling_ibm_models", "docling_parse", "torch", "torchvision",
               "transformers", "rtree", "psutil")
    if any(find_spec(module) is None for module in modules):
        return "missing_dependencies", None, 0
    import psutil

    try:
        budget = int(os.environ.get("LEORNIAN_DOCLING_TABLE_MIB", "0"))
    except ValueError:
        budget = 0
    # Linux limits virtual address space. Windows limits committed process memory.
    minimum = 1536 if os.name == "nt" else 3072
    if not minimum <= budget <= 4096 or psutil.virtual_memory().available < budget * 1024**2:
        return "insufficient_memory", None, 0
    return "ready", root, budget


def missing_tables(blocks):
    pages = defaultdict(list)
    for block in blocks:
        pages[block["source_page"]].append(block)
    for number, page in pages.items():
        if any(block["kind"] == "table" for block in page):
            continue
        for i, block in enumerate(page):
            if not CAPTION.match(block["text"].strip().lstrip("#* ")):
                continue
            rows = [b["text"] for b in page[i + 1:i + 20]]
            if sum(len(re.findall(r"\d+", row)) >= 2 for row in rows) >= 3:
                yield number
                break


def extract_tables(content, pages, artifacts):
    """One converter per isolated batch. Never enable OCR, plugins or remote models."""
    from docling.datamodel.base_models import DocumentStream, InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption
    from docling.pipeline.standard_pdf_pipeline import StandardPdfPipeline

    options = PdfPipelineOptions(
        artifacts_path=artifacts, do_ocr=False, do_table_structure=True,
        enable_remote_services=False, allow_external_plugins=False,
    )
    options.accelerator_options.num_threads = 1
    converter = DocumentConverter(
        allowed_formats=[InputFormat.PDF],
        format_options={InputFormat.PDF: PdfFormatOption(
            pipeline_cls=StandardPdfPipeline, pipeline_options=options,
        )},
    )
    tables = []
    for page in pages:
        result = converter.convert(
            DocumentStream(name="material.pdf", stream=io.BytesIO(content)),
            page_range=(page, page), raises_on_error=False,
        )
        if result.status.value != "success":
            continue
        for table in result.document.tables:
            if not table.prov or any(p.page_no != page for p in table.prov):
                continue
            cells = sorted(table.data.table_cells, key=lambda c: (
                c.start_row_offset_idx, c.start_col_offset_idx,
            ))
            if table.data.num_cols < 2 or not any(cell.column_header for cell in cells):
                continue
            markdown = table.export_to_markdown(doc=result.document)
            # The original caption stays in its own source block.
            lines = [line for line in markdown.splitlines() if line.startswith("|")]
            if len(lines) < 3:
                continue
            tables.append({
                "page": page, "text": "\n".join(lines),
                "cells": [cell.text for cell in cells if cell.text],
            })
    return {"tables": tables, "version": version("docling-slim")}


def _plain(text):
    # Remove only known numeric formatting. A literal a*b, a**2 or a_b carries meaning.
    text = re.sub(r"</?(?:u|b|strong|em)>", "", text)
    text = re.sub(r"(?<!\w)_([.·])_(?!\w)", r"\1", text)
    return re.sub(r"(?<!\w)\*\*([0-9.·]+)\*\*(?!\w)", r"\1", text)


def _normalized(text):
    return re.sub(r"</?sup>|\s", "", _plain(text))


def _restore_powers(original, markdown):
    if "<sup>" not in original:
        return markdown
    source = _plain(original)
    # Only align a complete scientific-notation cell. Equal-looking literal values
    # elsewhere in the table must not silently become powers.
    expression = r"(?<![\d.])(\d+(?:\s*\.\s*\d+)?)\s*·\s*10\s*"
    powers = re.findall(expression + r"<sup>([+-]?\d+)</sup>", source)
    if source.count("<sup>") != len(powers):
        return None
    mapped = {f"{_normalized(n)}·10{p}": f"{_normalized(n)} · 10^{p}" for n, p in powers}
    if any(f"{_normalized(n)}·10{p}" in mapped for n, p in re.findall(
        expression + r"([+-]?\d+)\b", source,
    )):
        return None
    needed = Counter(f"{_normalized(n)}·10{p}" for n, p in powers)
    cells = markdown.split("|")
    for index, cell in enumerate(cells):
        key = _normalized(cell)
        if key in mapped:
            cells[index] = f" {mapped[key]} "
            needed[key] -= 1
    return None if any(count > 0 for count in needed.values()) else "|".join(cells)


def _matched_grid(blocks, grid):
    cells = "".join(_normalized(cell) for cell in grid["cells"])
    if not cells:
        return None
    for first, block in enumerate(blocks):
        if block.get("source_page") != grid["page"] or block["kind"] != "paragraph":
            continue
        normalized = ""
        for last in range(first, len(blocks)):
            part = blocks[last]
            if part["source_page"] != grid["page"] or part["kind"] != "paragraph":
                break
            normalized += _normalized(part["text"])
            if not cells.startswith(normalized):
                break
            if cells == normalized:
                return first, last
    return None


def apply_tables(parsed, extracted):
    from leornian.modules.knowledge.file_parser import _assemble

    blocks = [dict(block) for block in parsed["blocks"]]
    changed = False
    for grid in extracted["tables"]:
        match = _matched_grid(blocks, grid)
        if not match:
            continue
        first, last = match
        original = "\n".join(row["text"] for row in blocks[first:last + 1])
        text = _restore_powers(original, grid["text"])
        if not text:
            continue
        blocks[first:last + 1] = [{**blocks[first], "text": text, "kind": "table"}]
        changed = True
    if not changed:
        return parsed
    return _assemble(
        blocks, pages=parsed["pages"], issues=parsed["issues"],
        parser_version=f"{parsed['parser_version']}+docling-{extracted['version']}.heron.tableformer",
    )


def enrich(content, parsed, run):
    pages = list(missing_tables(parsed["blocks"]))[:MAX_PAGES]
    if not pages:
        return parsed
    try:
        status, artifacts, budget = installation()
        if status != "ready":
            return parsed
        mode = "engine:tables:pdf:" + ",".join(map(str, pages))
        tables = run(content, mode, artifacts=artifacts, budget=budget)
        return apply_tables(parsed, tables)
    except (BusinessError, OSError, ValueError):
        return parsed
