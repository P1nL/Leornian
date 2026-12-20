"""Adapters for local parser libraries, invoked only in the limited parser process."""

import io
import re
from collections import defaultdict
from importlib.metadata import version

from leornian.modules.knowledge.course_engines import PARSERS
from leornian.modules.knowledge.file_parser import _assemble, _pdf, parse_file
from leornian.modules.knowledge.materials import parse_blocks
from leornian.modules.knowledge.pdf_chapters import apply_layout_chapters
from leornian.shared_kernel.errors import BusinessError


def _blocks(value):
    if not isinstance(value, str) or "\x00" in value:
        raise BusinessError("material_format_mismatch", "解析器没有返回可用的正文。")
    try:
        return parse_blocks(value, True)
    except BusinessError as exc:
        if exc.code != "precondition_failed":
            raise
        return parse_blocks(value, False)


def _pdf_text(content, parser, start, end):
    if parser == "docling":
        from docling.backend.pypdfium2_backend import PyPdfiumDocumentBackend
        from docling.datamodel.base_models import DocumentStream, InputFormat
        from docling.datamodel.pipeline_options import NativePdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption
        from docling.pipeline.native_pdf_pipeline import NativePdfPipeline

        options = PdfFormatOption(
            pipeline_cls=NativePdfPipeline, backend=PyPdfiumDocumentBackend,
            pipeline_options=NativePdfPipelineOptions(
                parser_threads=1, generate_page_images=False, generate_picture_images=False,
                enable_remote_services=False, allow_external_plugins=False,
            ),
        )
        converter = DocumentConverter(
            allowed_formats=[InputFormat.PDF], format_options={InputFormat.PDF: options},
        )
        result = converter.convert(
            DocumentStream(name="material.pdf", stream=io.BytesIO(content)), page_range=(start, end)
        )
        if result.status.value != "success":
            raise BusinessError("material_pdf_invalid", "Docling 未完成所选页面的解析。")
        return {
            number: result.document.export_to_markdown(page_no=number, escape_underscores=False)
            for number in result.document.pages
        }
    if parser == "liteparse":
        from liteparse import LiteParse

        result = LiteParse(
            target_pages=f"{start}-{end}", ocr_enabled=False, num_workers=1,
            quiet=True, output_format="markdown", extract_links=False,
        ).parse(content)
        if result.page_errors:
            raise BusinessError("material_pdf_invalid", "LiteParse 无法读取所选页面。")
        return {page.page_num: page.markdown or page.text for page in result.pages}
    import pymupdf
    import pymupdf4llm

    # The local text layout does not load OCR or the optional neural layout model.
    pymupdf4llm.use_layout(False)
    with pymupdf.open(stream=content, filetype="pdf") as source:
        result = pymupdf4llm.to_markdown(
            source, pages=list(range(start - 1, end)), page_chunks=True,
            write_images=False, show_progress=False,
        )
    return {int(page["metadata"]["page"]): page["text"] for page in result}


def _quality(text, baseline):
    if not text or "\x00" in text or "\ufffd" in text:
        return False
    meaningful = sum(char.isalnum() for char in text)
    return meaningful >= max(8, 0.8 * sum(char.isalnum() for char in baseline))


def _formula_loss(text, baseline):
    if "=" not in baseline or not text:
        return False
    for symbol, command in (("√", r"\sqrt"), ("∫", r"\int"), ("∑", r"\sum")):
        if symbol in baseline and symbol not in text and command not in text:
            return True
    return "√" in baseline and "<sup>" in text and r"\sqrt" not in text


def _preserve_examples(layout, baseline):
    def plain(text):
        return re.sub(r"[\W_]+", "", text.casefold())

    positions = [plain(row["text"]) for row in layout]
    for index, original in enumerate(baseline):
        source = original["text"].lstrip()
        prompt = source.startswith(">>>")
        if not prompt and not (source.startswith("# ") and re.search(r"\n\w+\s*=", source)):
            continue
        key = plain(source)
        if len(key) < 5:
            continue
        match = next((i for i, value in enumerate(positions) if value == key), None)
        if match is not None:
            layout[match].update(kind="code", text=original["text"])
            continue
        if key[:16] in "".join(positions):
            continue
        # Restore a dropped example only at an unambiguous following source anchor.
        if index + 1 >= len(baseline):
            continue
        anchor = plain(baseline[index + 1]["text"])[:20]
        matches = [i for i, value in enumerate(positions) if anchor and anchor in value]
        if len(matches) == 1:
            layout.insert(matches[0], {**original, "kind": "code"})
            positions.insert(matches[0], key)


def automatic_pdf(content, start, end, priority, fallback, structure):
    original = _pdf(content, start, end)
    by_page = defaultdict(list)
    for block in original["blocks"]:
        by_page[block["source_page"]].append(block)
    pending = {}
    for page in original["pages"]:
        number = page["number"]
        baseline = "".join(row["text"] for row in by_page[number])
        if not baseline.strip():
            continue
        complex_layout = structure and ">>>" not in baseline and (
            len(re.findall(r"[\w,，。]{6,}[ \t]{5,}[\w,，。]{6,}", baseline)) >= 4
            or re.search(r"[∫∑√∂≈≤≥]", baseline)
        )
        preferred = "docling" if complex_layout else "pymupdf4llm"
        if structure and "=" in baseline and re.search(r"[∫∑√∂]", baseline):
            preferred = "liteparse"
        choices = list(dict.fromkeys([
            *priority, preferred, "pymupdf4llm", "liteparse", "docling", "builtin",
        ]))
        pending[number] = choices if fallback else choices[:1]
    used = set()
    while pending:
        first = min(pending)
        parser = pending[first][0]
        last = first
        while last + 1 in pending and pending[last + 1][0] == parser:
            last += 1
        try:
            values = {} if parser == "builtin" else _pdf_text(content, parser, first, last)
        except (ImportError, RuntimeError, TypeError, ValueError, KeyError, OSError, BusinessError):
            if not fallback:
                raise
            values = {}
        for number in range(first, last + 1):
            baseline = by_page[number]
            value = values.get(number)
            if parser == "builtin":
                del pending[number]
                continue
            source_text = "".join(r["text"] for r in baseline)
            intact = _quality(value, source_text)
            if structure and _formula_loss(value, source_text):
                intact = False
            layout = _blocks(value) if intact else []
            # Native PDF text cells can split a single code line into dozens of fragments.
            fragmented = (
                len(layout) > max(24, 3 * len(baseline))
                and sum(len(row["text"].strip()) < 16 for row in layout) > len(layout) // 3
            )
            if not layout or fragmented:
                pending[number].pop(0)
                if not pending[number]:
                    if not fallback:
                        raise BusinessError(
                            "material_quality_pending", "所选解析器未保留原页文字。"
                        )
                    del pending[number]
                continue
            _preserve_examples(layout, baseline)
            chapter = baseline[0]["section_path"] if baseline else []
            headings = {
                " ".join(b["text"].split()): b for b in baseline if b.get("layout_heading_level")
            }
            for block in layout:
                title = " ".join(block["text"].strip().lstrip("# ").strip("* ").split())
                known = headings.get(title)
                if known:
                    chapter = known["section_path"]
                    block.update(kind="heading", layout_heading_level=known["layout_heading_level"])
                elif block["kind"] == "heading":
                    chapter = block["section_path"]
                block.update(source_page=number, section_path=chapter)
            by_page[number] = layout
            page = original["pages"][number - start]
            page.update(method="embedded_text", requires_ocr=False, reason_code=None)
            used.add(parser)
            del pending[number]
    if not any(page["requires_ocr"] for page in original["pages"]):
        original["issues"] = [issue for issue in original["issues"] if issue != "pdf_ocr_pending"]
    return _assemble(
        apply_layout_chapters([b for n in sorted(by_page) for b in by_page[n]]),
        pages=original["pages"], issues=original["issues"],
        parser_version="auto.pdf.v1." + ".".join(sorted(used or {"builtin"})),
    )


def pdf(content, parser, start, end):
    original = _pdf(content, start, end)
    if all(page["requires_ocr"] for page in original["pages"]):
        # The original OCR workflow owns image regions and authorizations.
        return original["blocks"], original
    values = _pdf_text(content, parser, start, end)
    if set(values) != {page["number"] for page in original["pages"]}:
        raise BusinessError("material_pdf_invalid", "解析器没有保留原 PDF 页号。")
    blocks, by_page = [], {}
    for block in original["blocks"]:
        by_page.setdefault(block["source_page"], []).append(block)
    for page in original["pages"]:
        number = page["number"]
        baseline = by_page.get(number, [])
        if page["requires_ocr"]:
            blocks.extend(baseline)
            continue
        layout = _blocks(values[number])
        if not layout and baseline:
            raise BusinessError("material_pdf_invalid", "所选解析器未能提取原页文字。")
        titles = {
            " ".join(row["text"].split()): row
            for row in baseline if row.get("layout_heading_level")
        }
        chapter = baseline[0]["section_path"] if baseline else []
        for block in layout:
            title = " ".join(block["text"].strip().lstrip("# ").strip("* ").split())
            known = titles.get(title)
            if known:
                chapter = known["section_path"]
                block["layout_heading_level"] = known["layout_heading_level"]
                block["kind"] = "heading"
            elif block["kind"] == "heading":
                block["kind"] = "paragraph"
            block.update(source_page=number, section_path=chapter)
            blocks.append(block)
    return apply_layout_chapters(blocks), original


def _docx_parts(text, original):
    # These converters do not expose the same Word XML locations as the course reader.
    # Keep an exact original part only when the rendered text identifies it uniquely.
    def key(text):
        return " ".join(re.sub(r"(?m)^#{1,6} +", "", text).split())

    source, rendered = defaultdict(list), defaultdict(list)
    for row in original["blocks"]:
        source[key(row["text"])].append(row)
    for row in _blocks(text):
        rendered[key(row["text"])].append(row)
    matches = {
        k: rows[0] for k, rows in rendered.items()
        if k and len(rows) == 1 and len(source.get(k, [])) == 1
    }
    if not matches and source:
        raise BusinessError("material_format_mismatch", "无法将解析文字定位到 Word 原来的段落。")
    return [
        {**row, "text": match["text"]} if (match := matches.get(key(row["text"]))) else row
        for row in original["blocks"]
    ]


def _office(content, parser, fmt):
    original = parse_file(content, fmt)  # Apply the original format/size checks and retain images.
    if parser == "markitdown":
        from markitdown import StreamInfo
        from markitdown.converters import DocxConverter

        text = DocxConverter().convert(
            io.BytesIO(content), StreamInfo(extension=".docx"),
        ).text_content
        return _docx_parts(text, original), original
    from docling.datamodel.base_models import DocumentStream, InputFormat
    from docling.document_converter import DocumentConverter

    converter = DocumentConverter(allowed_formats=[InputFormat[fmt.upper()]])
    document = converter.convert(DocumentStream(name=f"source.{fmt}", stream=io.BytesIO(content)))
    if document.status.value != "success":
        raise BusinessError("material_format_mismatch", "Docling 没有完整解析此文件。")
    if fmt == "docx":
        text = document.document.export_to_markdown(escape_underscores=False)
        return _docx_parts(text, original), original
    blocks = []
    slide_numbers = [
        page["number"] for page in original["pages"] if not page["requires_ocr"]
    ]
    if set(document.document.pages) != set(range(1, len(slide_numbers) + 1)):
        raise BusinessError("material_format_mismatch", "Docling 未保留 PPTX 的放映顺序。")
    for slide, number in enumerate(slide_numbers, 1):
        baseline = [row for row in original["blocks"] if row["source_page"] == number]
        layout = _blocks(
            document.document.export_to_markdown(page_no=slide, escape_underscores=False)
        )
        if not layout and baseline:
            raise BusinessError("material_format_mismatch", "Docling 未保留幻灯片上的正文。")
        path = baseline[0]["section_path"] if baseline else []
        blocks.extend({**row, "source_page": number, "section_path": path} for row in layout)
    return blocks, original


def parse_with_engine(content, mode):
    _, parser, fmt, *bounds = mode.split(":")
    if parser == "auto" and fmt == "pdf":
        start, end, priority, fallback, structure = bounds
        return automatic_pdf(
            content, int(start), int(end), list(filter(None, priority.split(","))),
            fallback == "1", structure == "1",
        )
    if parser not in PARSERS or fmt not in PARSERS[parser][1]:
        raise BusinessError("material_format_mismatch", "解析器不支持此文件类型。")
    try:
        if fmt == "pdf":
            start, end = map(int, bounds)
            blocks, original = pdf(content, parser, start, end)
        else:
            blocks, original = _office(content, parser, fmt)
        installed = version("docling-slim" if parser == "docling" else parser)
    except ImportError as exc:
        raise BusinessError("material_parser_unavailable", "所选本机解析器未安装。") from exc
    except BusinessError:
        raise
    except (RuntimeError, TypeError, ValueError, KeyError, OSError) as exc:
        raise BusinessError("material_format_mismatch", "所选解析器未能读取此文件。") from exc
    if not blocks and original["blocks"]:
        raise BusinessError("material_format_mismatch", "所选解析器未返回正文。")
    return _assemble(
        blocks, pages=original["pages"], issues=original["issues"],
        parser_version=f"{parser}-{installed}.course-local.v1",
    )
