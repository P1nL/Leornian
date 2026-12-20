"""Infer navigation headings from visible lines, never from generated text."""

import re
from collections import Counter

CHAPTER = re.compile(r"^(?:chapter|part)\s+[\divxlcdm]+\b|^第[一二三四五六七八九十百\d]+[篇章节]",
                     re.IGNORECASE)
NUMBERED = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){1,4})[.)]?\s+\S")
FIGURE_CAPTION = re.compile(r"^(?:fig(?:ure)?\.?\s*\d+|图\s*\d+)[.:：、\s]", re.IGNORECASE)


def figure_regions(blocks):
    """Anchor a caption to its source block without inferring the contents of the figure."""
    regions = []
    for index, block in enumerate(blocks):
        if block["kind"] not in {"paragraph", "heading"}:
            continue
        text = block["text"].lstrip("#* \t")
        if not FIGURE_CAPTION.match(text):
            continue
        regions.append({
            "ordinal": len(regions), "kind": "figure_caption", "label": text.strip()[:300],
            "section_path": block["section_path"], "after_block": index,
        })
    return regions


def heading_lines(page, extracted):
    lines = []
    for block in page.get_text("dict", flags=0).get("blocks", []):
        for line in block.get("lines", []):
            spans = [span for span in line["spans"] if span["text"].strip()]
            if spans and line["dir"][0] > 0.95:
                lines.append((
                    " ".join("".join(span["text"] for span in spans).split()),
                    min(span["size"] for span in spans),
                    all(span["flags"] & 16 for span in spans),
                    any(span["flags"] & 8 for span in spans),
                    line["bbox"][1],
                ))
    sizes = Counter()
    for text, size, _, mono, _ in lines:
        if len(text) >= 15 and not mono:
            sizes[round(size, 1)] += len(text)
    if not sizes:
        return {}
    body = sizes.most_common(1)[0][0]
    raw_counts = Counter(" ".join(line.split()) for line in extracted.splitlines())
    found = {}
    for title, size, bold, mono, y in lines:
        numbered = NUMBERED.match(title)
        chapter = CHAPTER.match(title)
        if (
            mono or not 4 <= len(title) <= 120 or raw_counts[title] != 1
            or re.search(r"[\[\]{}();=]|[.!?。！？]$|\.{3,}\s*\d+$", title)
            or not 0.065 <= y / page.rect.height <= 0.84
        ):
            continue
        if chapter and size >= body * 1.19:
            found[title] = 1
        elif numbered and size >= body * 1.12:
            found[title] = min(4, numbered[1].count(".") + 1)
        elif bold and size >= body * 1.55 and len(title.split()) <= 14:
            found[title] = 1
    return found


def pdf_page_blocks(value, number, headings, parse_blocks):
    if not headings:
        return [{**block, "source_page": number} for block in parse_blocks(value, False)]
    result, pending = [], []
    for line in value.splitlines(keepends=True):
        level = headings.get(" ".join(line.split()))
        if level:
            result.extend(parse_blocks("".join(pending), False))
            pending.clear()
            result.append(dict(
                kind="heading", section_path=[], text=line, layout_heading_level=level,
            ))
        else:
            pending.append(line)
    result.extend(parse_blocks("".join(pending), False))
    return [{**block, "source_page": number} for block in result]


def apply_layout_chapters(blocks):
    """Continue a heading across adjacent parse parts, but not across missing pages."""
    chapter, last_page = [], None
    for block in blocks:
        page = block["source_page"]
        if last_page is not None and page > last_page + 1:
            chapter = []
        if level := block.get("layout_heading_level"):
            chapter = [*chapter[: level - 1], block["text"].strip()]
        if chapter:
            block["section_path"] = list(chapter)
        last_page = page
    return blocks
