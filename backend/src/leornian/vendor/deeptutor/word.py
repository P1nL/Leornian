# Adapted from HKUDS/DeepTutor 122cd984, deeptutor/co_writer/docx_converter.py; Apache-2.0.
from __future__ import annotations

from collections import deque

from io import BytesIO

import re

from typing import Any, Iterator

_HYPERLINK_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink"

_CODE_FONT = "Consolas"

_XML_INVALID_TEXT = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")

_XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"

_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")

_MD_UL_RE = re.compile(r"^[-*+]\s+(.*)$")

_MD_OL_RE = re.compile(r"^\d+[.)]\s+(.*)$")

_MD_QUOTE_RE = re.compile(r"^>\s?(.*)$")

_MD_HR_RE = re.compile(r"^(-{3,}|\*{3,}|_{3,})$")

_MD_TABLE_SEP_RE = re.compile(r"^\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")

_MD_FENCE_RE = re.compile(r"^```")

_INLINE_RE = re.compile(
    r"\[(?P<link_text>[^\]\n]*)\]\((?P<link_href>[^)\s]*)\)"
    r"|`(?P<code>[^`\n]+)`"
    r"|\*\*\*(?P<bi>[^\n]+?)\*\*\*"
    r"|\*\*(?P<b1>[^\n]+?)\*\*"
    r"|__(?P<b2>[^\n]+?)__"
    r"|~~(?P<strike>[^\n]+?)~~"
    r"|\*(?P<i1>[^\n]+?)\*"
    # ``_`` emphasis only at a word boundary (CommonMark): ``snake_case_word``
    # is literal, not italic ``case``. ``*`` above may still emphasise intra-word.
    r"|(?<!\w)_(?!_)(?P<i2>[^\n]+?)(?<!_)_(?!\w)"
)

_ESCAPABLE = set("\\`*_[]~|<>#+-.!()")

_UNESCAPED_PIPE_RE = re.compile(r"(?<!\\)(?:\\\\)*\|")

_MASK = "\x00"

class DocxConversionError(Exception):
    pass

def _docx_module() -> Any:
    """Import ``docx`` on demand, translating a missing dependency."""
    try:
        import docx
        import docx.oxml
        import docx.oxml.ns
        import docx.table
        import docx.text.paragraph
    except ImportError as exc:  # pragma: no cover - dependency is declared
        raise DocxConversionError(
            "Word support is unavailable because python-docx is not installed."
        ) from exc
    return docx

def markdown_to_docx(content: str, title: str = "") -> bytes:
    del title  # any heading already lives in the markdown body
    docx = _docx_module()
    document = docx.Document()
    content = _XML_INVALID_TEXT.sub("", content or "")
    lines = content.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if not stripped:
            index += 1
            continue
        if _MD_FENCE_RE.match(stripped):
            index = _append_code_block(document, lines, index)
            continue
        if (
            stripped.startswith("|")
            and index + 1 < len(lines)
            and _MD_TABLE_SEP_RE.match(lines[index + 1].strip())
        ):
            index = _append_markdown_table(document, lines, index)
            continue
        heading = _MD_HEADING_RE.match(stripped)
        if heading:
            level = min(len(heading.group(1)), 6)
            text = heading.group(2).strip()
            if text:
                _append_styled_paragraph(document, text, f"Heading {level}", heading_level=level)
            index += 1
            continue
        if _MD_HR_RE.match(stripped):
            index += 1
            continue
        quote = _MD_QUOTE_RE.match(stripped)
        if quote:
            _append_styled_paragraph(document, quote.group(1), "Quote")
            index += 1
            continue
        indent = _leading_indent(line)
        unordered = _MD_UL_RE.match(stripped)
        if unordered:
            _append_styled_paragraph(
                document, unordered.group(1), _list_style("List Bullet", indent)
            )
            index += 1
            continue
        ordered = _MD_OL_RE.match(stripped)
        if ordered:
            _append_styled_paragraph(document, ordered.group(1), _list_style("List Number", indent))
            index += 1
            continue
        paragraph = document.add_paragraph()
        _add_inline_runs(paragraph, stripped)
        index += 1
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()

def _leading_indent(line: str) -> int:
    expanded = line.replace("\t", "    ")
    return min((len(expanded) - len(expanded.lstrip(" "))) // 2, 2)

def _list_style(base: str, indent: int) -> str:
    return base if indent <= 0 else f"{base} {indent + 1}"

def _append_styled_paragraph(
    document: Any, text: str, style: str, *, heading_level: int | None = None
) -> None:
    try:
        paragraph = document.add_paragraph(style=style)
    except (KeyError, ValueError):
        if heading_level is not None:
            paragraph = document.add_heading("", level=heading_level)
        else:
            paragraph = document.add_paragraph()
    _add_inline_runs(paragraph, text)

def _append_code_block(document: Any, lines: list[str], index: int) -> int:
    index += 1
    collected: list[str] = []
    while index < len(lines):
        if _MD_FENCE_RE.match(lines[index].strip()):
            index += 1
            break
        collected.append(lines[index])
        index += 1
    for line in collected or [""]:
        paragraph = document.add_paragraph()
        run = paragraph.add_run(line)
        run.font.name = _CODE_FONT
    return index

def _append_markdown_table(document: Any, lines: list[str], index: int) -> int:
    rows: list[list[str]] = [_split_table_row(lines[index])]
    index += 2
    while index < len(lines) and lines[index].strip().startswith("|"):
        rows.append(_split_table_row(lines[index]))
        index += 1
    cols = max((len(row) for row in rows), default=0)
    if cols == 0:
        return index
    table = document.add_table(rows=len(rows), cols=cols)
    try:
        table.style = "Table Grid"
    except (KeyError, ValueError):
        pass
    for r_idx, row in enumerate(rows):
        for c_idx in range(cols):
            table.rows[r_idx].cells[c_idx].text = row[c_idx] if c_idx < len(row) else ""
    return index

def _split_table_row(line: str) -> list[str]:
    r"""Split on unescaped ``|`` so that ``\|`` stays inside a cell."""
    stripped = line.strip()
    cells: list[str] = []
    start = 0
    for match in _UNESCAPED_PIPE_RE.finditer(stripped):
        pos = match.end() - 1
        cells.append(stripped[start:pos])
        start = pos + 1
    cells.append(stripped[start:])
    if cells and not cells[0].strip():
        cells.pop(0)
    if cells and not cells[-1].strip():
        cells.pop()
    return [_unescape_md(cell.strip()) for cell in cells]

def _unescape_md(text: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text) and text[i + 1] in _ESCAPABLE:
            out.append(text[i + 1])
            i += 2
        else:
            out.append(text[i])
            i += 1
    return "".join(out)

def _mask_escapes(text: str) -> tuple[str, deque[str]]:
    r"""Replace ``\X`` escapes with a sentinel so markers cannot match them."""
    out: list[str] = []
    saved: deque[str] = deque()
    i = 0
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text) and text[i + 1] in _ESCAPABLE:
            saved.append(text[i + 1])
            out.append(_MASK)
            i += 2
        else:
            out.append(text[i])
            i += 1
    return "".join(out), saved

def _unmask(fragment: str, saved: deque[str]) -> str:
    if _MASK not in fragment:
        return fragment
    return "".join(saved.popleft() if ch == _MASK else ch for ch in fragment)

def _add_inline_runs(paragraph: Any, text: str) -> None:
    # A literal NUL in the input collides with the escape sentinel ``_MASK``
    # and would make ``_unmask`` pop a saved char that was never stored. NUL is
    # not valid XML text content anyway, so drop it before masking.
    text = _XML_INVALID_TEXT.sub("", text)
    masked, saved = _mask_escapes(text)
    cursor = 0
    for match in _INLINE_RE.finditer(masked):
        if match.start() > cursor:
            paragraph.add_run(_unmask(masked[cursor : match.start()], saved))
        groups = match.groupdict()
        if groups["link_text"] is not None:
            _add_hyperlink(
                paragraph,
                _unmask(groups["link_text"], saved),
                _unmask(groups["link_href"] or "", saved),
            )
        elif groups["code"] is not None:
            run = paragraph.add_run(_unmask(groups["code"], saved))
            run.font.name = _CODE_FONT
        elif groups["bi"] is not None:
            run = paragraph.add_run(_unmask(groups["bi"], saved))
            run.bold = True
            run.italic = True
        elif groups["b1"] is not None or groups["b2"] is not None:
            run = paragraph.add_run(_unmask(groups["b1"] or groups["b2"] or "", saved))
            run.bold = True
        elif groups["strike"] is not None:
            run = paragraph.add_run(_unmask(groups["strike"], saved))
            run.font.strike = True
        else:
            run = paragraph.add_run(_unmask(groups["i1"] or groups["i2"] or "", saved))
            run.italic = True
        cursor = match.end()
    if cursor < len(masked):
        paragraph.add_run(_unmask(masked[cursor:], saved))

def _add_hyperlink(paragraph: Any, text: str, url: str) -> None:
    if not text:
        return
    if not url:
        paragraph.add_run(text)
        return
    docx = _docx_module()
    qn = docx.oxml.ns.qn
    try:
        r_id = paragraph.part.relate_to(url, _HYPERLINK_REL, is_external=True)
        link = docx.oxml.OxmlElement("w:hyperlink")
        link.set(qn("r:id"), r_id)
        run = docx.oxml.OxmlElement("w:r")
        r_pr = docx.oxml.OxmlElement("w:rPr")
        style = docx.oxml.OxmlElement("w:rStyle")
        style.set(qn("w:val"), "Hyperlink")
        r_pr.append(style)
        run.append(r_pr)
        node = docx.oxml.OxmlElement("w:t")
        node.text = text
        node.set(_XML_SPACE, "preserve")
        run.append(node)
        link.append(run)
        paragraph._p.append(link)
    except Exception:
        paragraph.add_run(text)
