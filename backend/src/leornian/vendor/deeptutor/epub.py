# Adapted from HKUDS/DeepTutor 122cd984, deeptutor/utils/document_extractor.py; Apache-2.0.
from __future__ import annotations

from dataclasses import dataclass

import logging

from pathlib import Path, PurePosixPath

import posixpath

import re

from typing import Any

from urllib.parse import unquote

import zipfile

logger = logging.getLogger(__name__)

_EPUB_CONTENT_EXTENSIONS: frozenset[str] = frozenset({".xhtml", ".html", ".htm"})

_EPUB_CONTAINER_PATH = "META-INF/container.xml"

_EPUB_MAX_MEMBERS = 4096

_EPUB_MAX_MEMBER_BYTES = 20 * 1024 * 1024

_EPUB_MAX_TOTAL_UNCOMPRESSED_BYTES = 200 * 1024 * 1024

_EPUB_MAX_COMPRESSION_RATIO = 200.0

class DocumentExtractionError(Exception):
    """Base class for extraction failures. ``str(exc)`` is user-friendly."""

    def __init__(self, message: str, filename: str = "") -> None:
        super().__init__(message)
        self.filename = filename

class CorruptDocumentError(DocumentExtractionError):
    pass

class DocumentTooLargeError(DocumentExtractionError):
    pass

@dataclass(frozen=True, slots=True)
class EpubOutlineItem:
    """One EPUB navigation entry resolved to a spine locator."""

    locator: int
    title: str
    level: int = 1
    source_href: str = ""
    source_anchor: str = ""

def _ext(filename: str) -> str:
    return PurePosixPath(filename or "").suffix.lower()

def _epub_parse_member(zf: zipfile.ZipFile, member: str, filename: str) -> Any | None:
    """Parse one XML/XHTML member, returning ``None`` when unreadable.

    Real-world EPUBs occasionally ship sloppy XHTML (undeclared entities,
    stray tags); a single bad chapter must not sink the whole book, so parse
    failures are logged and skipped instead of raising.
    """
    try:
        return _parse_xml_member(zf, member, filename)
    except CorruptDocumentError as exc:
        logger.warning("EPUB %s: skipping unparseable member %s (%s)", filename, member, exc)
        return None

def _epub_html_members(names: list[str]) -> list[str]:
    """Archive members that look like XHTML content, in archive order."""
    return [name for name in names if _ext(name) in _EPUB_CONTENT_EXTENSIONS]

def _epub_is_packaging_residue(name: str) -> bool:
    """Whether an archive member is packaging leftovers, not book content.

    macOS writes a ``__MACOSX/`` tree of AppleDouble resource forks (``._x``)
    alongside the real files. They carry the content file's extension while
    holding binary metadata, so a fallback that matches on extension alone
    reads them as chapters.
    """
    return any(part == "__MACOSX" or part.startswith(".") for part in name.split("/") if part)

def _epub_open_package(
    zf: zipfile.ZipFile,
    filename: str,
) -> tuple[list[str], str, Any | None]:
    """Locate an EPUB's package document: content members, OPF path, OPF root.

    The standard chain is ``META-INF/container.xml`` -> ``rootfile`` -> OPF.
    Finder's "Compress" wraps the selection in a folder, which puts that whole
    chain one level down; looking only at the archive root made every such
    book fall back to extension matching, losing spine order and picking up
    ``__MACOSX`` resource forks as chapters (#1447). Resolving the wrapper
    here keeps both readers of the package — spine and navigation — agreeing
    on where the book is.
    """
    names = [name for name in zf.namelist() if not _epub_is_packaging_residue(name)]
    container = next((name for name in names if name.endswith(_EPUB_CONTAINER_PATH)), "")
    if not container:
        return names, "", None
    prefix = container[: -len(_EPUB_CONTAINER_PATH)]

    container_root = _epub_parse_member(zf, container, filename)
    if container_root is None:
        return names, "", None

    rootfile = ""
    for node in container_root.iter():
        if _local_name(node.tag) == "rootfile":
            rootfile = node.get("full-path") or ""
            break
    opf_path = f"{prefix}{rootfile}" if rootfile else ""
    if not opf_path or opf_path not in set(names):
        return names, "", None

    return names, opf_path, _epub_parse_member(zf, opf_path, filename)

def _epub_content_files(zf: zipfile.ZipFile, filename: str) -> list[str]:
    """Resolve the XHTML content documents of an EPUB in reading order.

    Falls back to every HTML/XHTML member in archive order when package
    metadata is missing or unusable.
    """
    names, opf_path, opf_root = _epub_open_package(zf, filename)
    name_set = set(names)
    if opf_root is None:
        return _epub_html_members(names)

    manifest: dict[str, str] = {}
    spine_ids: list[str] = []
    for node in opf_root.iter():
        name = _local_name(node.tag)
        if name == "item":
            item_id = node.get("id")
            href = node.get("href")
            if item_id and href:
                manifest[item_id] = href
        elif name == "itemref":
            idref = node.get("idref")
            if idref:
                spine_ids.append(idref)

    opf_dir = posixpath.dirname(opf_path)
    ordered: list[str] = []
    seen: set[str] = set()
    for idref in spine_ids:
        href = manifest.get(idref)
        if not href:
            continue
        member = posixpath.normpath(posixpath.join(opf_dir, unquote(href.split("#", 1)[0])))
        if member in name_set and member not in seen:
            ordered.append(member)
            seen.add(member)
    return ordered or _epub_html_members(names)

def _epub_element_text(node: Any) -> str:
    return re.sub(r"\s+", " ", "".join(node.itertext())).strip()

def _epub_package_navigation(
    zf: zipfile.ZipFile,
    filename: str,
    spine_members: list[str],
) -> list[EpubOutlineItem]:
    """Read EPUB3 nav or EPUB2 NCX entries and map them to spine locators."""
    _, opf_path, opf_root = _epub_open_package(zf, filename)
    if opf_root is None:
        return []

    opf_dir = posixpath.dirname(opf_path)
    nav_member = ""
    ncx_member = ""
    spine_toc = ""
    manifest: dict[str, tuple[str, str]] = {}
    for node in opf_root.iter():
        name = _local_name(node.tag)
        if name == "item":
            item_id = str(node.get("id") or "")
            href = str(node.get("href") or "")
            properties = str(node.get("properties") or "")
            media_type = str(node.get("media-type") or "")
            if item_id and href:
                manifest[item_id] = (href, media_type)
                if "nav" in properties.split():
                    nav_member = posixpath.normpath(
                        posixpath.join(opf_dir, unquote(href.split("#", 1)[0]))
                    )
        elif name == "spine":
            spine_toc = str(node.get("toc") or "")

    if spine_toc in manifest:
        href, media_type = manifest[spine_toc]
        if media_type == "application/x-dtbncx+xml" or href.lower().endswith(".ncx"):
            ncx_member = posixpath.normpath(posixpath.join(opf_dir, unquote(href.split("#", 1)[0])))

    locator_by_member = {member: index for index, member in enumerate(spine_members, start=1)}

    def resolve_target(href: str, base_member: str) -> tuple[int, str, str]:
        raw_path, separator, raw_anchor = href.partition("#")
        path = unquote(raw_path)
        member = posixpath.normpath(posixpath.join(posixpath.dirname(base_member), path))
        return (
            locator_by_member.get(member, 0),
            member,
            unquote(raw_anchor) if separator else "",
        )

    rows: list[EpubOutlineItem] = []
    if nav_member:
        nav_root = _epub_parse_member(zf, nav_member, filename)
        if nav_root is not None:
            nav_nodes = [node for node in nav_root.iter() if _local_name(node.tag) == "nav"]
            toc_nav = next(
                (
                    node
                    for node in nav_nodes
                    if "toc"
                    in str(
                        node.get("{http://www.idpf.org/2007/ops}type")
                        or node.get("epub:type")
                        or ""
                    ).split()
                ),
                nav_nodes[0] if nav_nodes else None,
            )

            def walk_nav(node: Any, level: int) -> None:
                for child in node:
                    name = _local_name(child.tag)
                    if name == "li":
                        link = next(
                            (item for item in child if _local_name(item.tag) in {"a", "span"}),
                            None,
                        )
                        href = str(link.get("href") or "") if link is not None else ""
                        title = _epub_element_text(link) if link is not None else ""
                        locator, source_href, source_anchor = (
                            resolve_target(href, nav_member) if href else (0, "", "")
                        )
                        if locator and title:
                            rows.append(
                                EpubOutlineItem(
                                    locator,
                                    title,
                                    max(1, level),
                                    source_href,
                                    source_anchor,
                                )
                            )
                        for item in child:
                            if _local_name(item.tag) == "ol":
                                walk_nav(item, level + 1)
                    elif name == "ol":
                        walk_nav(child, level)

            if toc_nav is not None:
                walk_nav(toc_nav, 1)

    if not rows and ncx_member:
        ncx_root = _epub_parse_member(zf, ncx_member, filename)
        if ncx_root is not None:

            def walk_ncx(node: Any, level: int) -> None:
                for point in node:
                    if _local_name(point.tag) != "navPoint":
                        continue
                    label = next(
                        (item for item in point.iter() if _local_name(item.tag) == "navLabel"),
                        None,
                    )
                    content = next(
                        (item for item in point if _local_name(item.tag) == "content"),
                        None,
                    )
                    title = _epub_element_text(label) if label is not None else ""
                    href = str(content.get("src") or "") if content is not None else ""
                    locator, source_href, source_anchor = (
                        resolve_target(href, ncx_member) if href else (0, "", "")
                    )
                    if locator and title:
                        rows.append(
                            EpubOutlineItem(
                                locator,
                                title,
                                max(1, level),
                                source_href,
                                source_anchor,
                            )
                        )
                    walk_ncx(point, level + 1)

            nav_map = next(
                (node for node in ncx_root.iter() if _local_name(node.tag) == "navMap"),
                None,
            )
            if nav_map is not None:
                walk_ncx(nav_map, 1)
    return rows

def _validate_epub_archive(zf: zipfile.ZipFile, filename: str) -> None:
    """Reject oversized or suspicious EPUB ZIPs before reading any member."""
    members = [info for info in zf.infolist() if not info.is_dir()]
    if len(members) > _EPUB_MAX_MEMBERS:
        raise DocumentTooLargeError(
            f"{filename}: EPUB has too many archive members ({len(members)})",
            filename=filename,
        )

    total = 0
    for info in members:
        if info.file_size > _EPUB_MAX_MEMBER_BYTES:
            raise DocumentTooLargeError(
                f"{filename}: EPUB member {info.filename} is too large",
                filename=filename,
            )
        total += info.file_size
        if total > _EPUB_MAX_TOTAL_UNCOMPRESSED_BYTES:
            raise DocumentTooLargeError(
                f"{filename}: EPUB uncompressed contents are too large",
                filename=filename,
            )
        if info.compress_size and info.file_size / info.compress_size > _EPUB_MAX_COMPRESSION_RATIO:
            raise DocumentTooLargeError(
                f"{filename}: EPUB member {info.filename} has a suspicious compression ratio",
                filename=filename,
            )

def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag

def _parse_xml_member(zf: zipfile.ZipFile, member: str, filename: str) -> Any | None:
    try:
        raw = zf.read(member)
    except KeyError:
        return None
    from defusedxml import ElementTree as DefusedElementTree
    from defusedxml.common import DefusedXmlException

    try:
        return DefusedElementTree.fromstring(raw)
    except (DefusedElementTree.ParseError, DefusedXmlException) as exc:
        raise CorruptDocumentError(
            f"{filename}: failed to parse {member} ({exc})", filename=filename
        ) from exc
