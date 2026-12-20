"""The isolated parser selects only the installed, explicitly registered publication engines."""

import io
import zipfile

from leornian.modules.knowledge.course_books import parse_book
from leornian.modules.knowledge.docx_parser import parse_docx
from leornian.shared_kernel.errors import BusinessError
from leornian.vendor.deeptutor.parser_signature import ParserSignature


def workbook(raw):
    from openpyxl import __version__, load_workbook

    from leornian.modules.knowledge.file_parser import _assemble

    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if len(z.infolist()) > 2000 or sum(e.file_size for e in z.infolist()) > 30_000_000:
                raise BusinessError("material_parser_limit", "Workbook exceeds unpacking limits.")
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=False, keep_links=False)
        blocks = []
        pages = []
        try:
            for sheet in wb.worksheets:
                if sheet.sheet_state != "visible":
                    continue
                page = len(pages) + 1
                pages.append(
                    dict(
                        number=page,
                        original_part=sheet.title,
                        method="embedded_text",
                        requires_ocr=False,
                        reason_code=None,
                        location_basis="document_part",
                    )
                )
                for i, row in enumerate(sheet.iter_rows()):
                    if i >= 10000 or len(row) > 128 or len(blocks) >= 10000:
                        raise BusinessError(
                            "material_parser_limit", "Split the workbook into smaller sheets."
                        )
                    text = "\t".join("" if c.value is None else str(c.value) for c in row).rstrip(
                        "\t"
                    )
                    if text.strip():
                        blocks.append(
                            dict(
                                kind="table",
                                text=text,
                                section_path=[sheet.title],
                                source_page=page,
                            )
                        )
        finally:
            wb.close()
    except (ValueError, OSError, KeyError, zipfile.BadZipFile) as exc:
        raise BusinessError("material_format_mismatch", "Invalid workbook.") from exc
    sig = ParserSignature.build(
        "openpyxl", __version__, {"formulas": "literal", "sheets": "visible"}
    )
    return _assemble(
        blocks,
        pages=pages,
        issues=[] if blocks else ["empty_body"],
        parser_version="worksheet." + sig.hash(),
    )


ENGINES = {
    "docx": parse_docx,
    "pptx": lambda b: parse_book(b, "pptx"),
    "epub": lambda b: parse_book(b, "epub"),
    "xlsx": workbook,
}
