# Adapted from HKUDS/DeepTutor 122cd984, deeptutor/utils/document_images.py; Apache-2.0.
from __future__ import annotations

import posixpath

import re

from typing import Any

import zipfile

def _local_name(tag: Any) -> str:
    if isinstance(tag, str) and "}" in tag:
        return tag.rsplit("}", 1)[-1]
    return tag if isinstance(tag, str) else ""

def _parse_xml(raw: bytes) -> Any:
    from defusedxml import ElementTree as DefusedElementTree

    return DefusedElementTree.fromstring(raw)

def _office_rels(zf: zipfile.ZipFile, rels_member: str) -> dict[str, str]:
    """rId → normalised archive path for internal media targets."""
    try:
        raw = zf.read(rels_member)
    except KeyError:
        return {}
    try:
        root = _parse_xml(raw)
    except Exception:
        return {}
    base = posixpath.dirname(posixpath.dirname(rels_member))  # …/word/_rels → …/word
    targets: dict[str, str] = {}
    for node in root.iter():
        if _local_name(node.tag) != "Relationship":
            continue
        if (node.get("TargetMode") or "").lower() == "external":
            continue
        rid = node.get("Id") or ""
        target = node.get("Target") or ""
        if rid and target:
            targets[rid] = posixpath.normpath(posixpath.join(base, target))
    return targets

_SLIDE_MEMBER_PATTERN = re.compile(r"ppt/slides/slide\d+\.xml")

def ordered_pptx_slide_members(zf: zipfile.ZipFile) -> list[str]:
    """Resolve slide parts in presentation order, with a metadata-free fallback."""
    names = set(zf.namelist())
    try:
        root = _parse_xml(zf.read("ppt/presentation.xml"))
    except Exception:
        root = None
    if root is not None and _local_name(root.tag) == "presentation":
        slide_ids = [node for node in root.iter() if _local_name(node.tag) == "sldId"]
        if not slide_ids:
            return []
        rels_member = "ppt/_rels/presentation.xml.rels"
        try:
            # An empty mapping can mean valid-but-unresolved relationships or
            # unreadable metadata. Only unreadable metadata permits fallback.
            _parse_xml(zf.read(rels_member))
        except Exception:
            pass
        else:
            targets = _office_rels(zf, rels_member)
            ordered: list[str] = []
            for node in slide_ids:
                rid = node.get(
                    "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
                )
                target = targets.get(rid or "", "").lstrip("/")
                if target in names:
                    ordered.append(target)
            return ordered
    # Keep best-effort extraction for older/minimal archives without usable
    # presentation metadata, rather than requiring python-pptx to read them.
    return sorted(
        (name for name in names if _SLIDE_MEMBER_PATTERN.fullmatch(name)),
        key=_natural_slide_key,
    )

def _natural_slide_key(name: str) -> list[int]:
    digits = re.findall(r"\d+", posixpath.basename(name))
    return [int(digits[0])] if digits else [0]
