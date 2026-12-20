"""Turn-local passage search over source bytes authorized by the caller."""

import re
from collections import OrderedDict
from dataclasses import dataclass
from hashlib import sha256
from heapq import nlargest
from itertools import groupby
from operator import attrgetter
from pathlib import PurePath
from threading import Lock

from leornian.modules.knowledge.file_parser import (
    MAX_FILE_BYTES,
    MAX_TEXT_BYTES,
    extract_file,
    parse_file,
)
from leornian.modules.knowledge.retrieval import ranges, terms
from leornian.modules.knowledge.source_candidates import selected_pdf_pages
from leornian.shared_kernel.errors import BusinessError

_FORMATS = {
    ".txt": "text", ".md": "markdown", ".markdown": "markdown", ".pdf": "pdf",
    ".docx": "docx", ".pptx": "pptx", ".xlsx": "xlsx", ".html": "html-main", ".epub": "epub",
    ".py": "text", ".java": "text", ".js": "text", ".ts": "text", ".cpp": "text",
}


@dataclass(frozen=True)
class LocalPassage:
    key: str
    digest: str
    text: str
    section: list[str]
    page: int | None
    start: int
    score: int


class LocalResearch:
    """One instance per turn. Rechecking the original precedes every parse-cache lookup."""

    def __init__(self):
        self._documents = OrderedDict()
        self._lock = Lock()

    @staticmethod
    def _pdf_blocks(data, digest, query, cached, cached_pages):
        if "metadata" not in cached:
            cached["metadata"] = extract_file(data, "pdf-outline")
        metadata = cached["metadata"]
        count = metadata["page_count"]
        selected = (
            list(range(1, count + 1)) if count <= 20 else selected_pdf_pages(metadata, [query])
        )
        pages = cached.get("pages", {})
        # Preserve overlaps with the previous chapter, release pages outside this selection.
        pages = {n: pages[n] for n in selected if n in pages}
        missing = set(selected).difference(pages)
        if missing:
            for n, texts in cached_pages(digest, missing).items():
                if n not in missing:
                    continue
                page = parse_file("\n\n".join(texts).encode(), "markdown")
                if page["blocks"] and not page["issues"]:
                    pages[n] = [{**block, "source_page": n} for block in page["blocks"]]
        pending = [n for n in selected if n not in pages]
        for _, group in groupby(enumerate(pending), key=lambda item: item[1] - item[0]):
            numbers = [n for _, n in group]
            start, end = numbers[0], numbers[-1]
            try:
                parsed = extract_file(data, f"engine:auto:pdf:{start}:{end}::1:1")
            except BusinessError as error:
                if error.code not in {"material_parser_limit", "material_parser_timeout"}:
                    raise
                parsed = extract_file(data, f"pdf-range:{start}:{end}")
            unreadable = {p["number"] for p in parsed["pages"] if p["requires_ocr"]}
            for n in numbers:
                pages[n] = []
            offsets = {}
            for block in parsed["blocks"]:
                page = block["source_page"]
                if page not in unreadable:
                    offset = offsets.setdefault(page, block["start"])
                    pages[page].append({**block, "start": block["start"] - offset})
        cached["pages"] = pages
        return [block for n in selected for block in pages[n]], (
            len(selected) < count or any(not pages[n] for n in selected)
        )

    def _read(self, key, query, read, cached_pages):
        fmt = _FORMATS.get(PurePath(key).suffix.lower())
        if not fmt:
            return None
        data = read(key, MAX_FILE_BYTES)
        if not data or len(data) > MAX_FILE_BYTES:
            return None
        digest = sha256(data).hexdigest()
        identity = (fmt, digest)
        with self._lock:
            cached = self._documents.pop(identity, {})
        if fmt == "pdf":
            blocks, partial = self._pdf_blocks(data, digest, query, cached, cached_pages)
        else:
            if "blocks" not in cached:
                parser = parse_file if fmt in {"text", "markdown"} else extract_file
                parsed = parser(data, fmt)
                cached["blocks"] = parsed["blocks"] if not parsed["issues"] else []
            blocks = cached["blocks"]
            partial = not blocks
        # Reuse a small working set, never the complete library or original file bytes.
        if sum(len(b["text"].encode()) for b in blocks) <= MAX_TEXT_BYTES:
            with self._lock:
                self._documents[identity] = cached
                if len(self._documents) > 4:
                    self._documents.popitem(last=False)
        return digest, blocks, partial

    def search(self, query, keys, *, read, cached_pages, limit):
        wanted = set(terms(query))
        identifiers = {
            token.casefold() for token in re.findall(r"`([a-zA-Z_]\w*)(?:\(\))?`", query)
        }
        partial = False

        def candidates():
            nonlocal partial
            for key in keys:
                try:
                    source = self._read(key, query, read, cached_pages)
                except (OSError, BusinessError, ValueError):
                    source = None
                if not source:
                    partial = True
                    continue
                digest, blocks, incomplete = source
                partial |= incomplete
                for block in blocks:
                    section = block.get("section_path") or []
                    heading_matches = len(wanted.intersection(terms(" ".join(section))))
                    for start, end in ranges(block["text"], kind=block["kind"]):
                        text = block["text"][start:end]
                        body_terms = set(terms(text))
                        if identifiers and not identifiers.intersection(body_terms):
                            continue
                        score = len(wanted.intersection(body_terms)) * 3 + heading_matches
                        if score:
                            yield LocalPassage(
                                key, digest, text, section, block.get("source_page"),
                                block["start"] + start, score,
                            )

        # nlargest preserves source order for equal scores and holds only k passages.
        hits = nlargest(limit, candidates(), key=attrgetter("score"))
        return hits, partial
