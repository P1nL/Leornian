"""Read publications in their declared order. Package members never leave the parser."""

import base64
import io
import posixpath
import zipfile
from urllib.parse import unquote, urlsplit

from defusedxml import ElementTree as ET
from defusedxml.common import DefusedXmlException
from lxml import etree
from PIL import Image

from leornian.modules.knowledge.file_parser import HtmlText, _assemble, page_image_regions
from leornian.shared_kernel.errors import BusinessError
from leornian.vendor.deeptutor import epub, slides
from leornian.vendor.deeptutor.parser_signature import ParserSignature


def _part(base, href):
    url = urlsplit(href)
    if url.scheme or url.netloc or "\\" in href:
        return ""
    path = posixpath.normpath(posixpath.join(posixpath.dirname(base), unquote(url.path)))
    return "" if path.startswith(("/", "../")) else path


def parse_book(content, fmt):
    pages, blocks, issues, unseen = [], [], [], []

    def page(member, **extra):
        number = len(pages) + 1
        pages.append(
            dict(
                number=number,
                original_part=member,
                method="embedded_text",
                requires_ocr=False,
                reason_code=None,
                location_basis="document_part",
            )
            | extra
        )
        return number

    def image(archive, member, parent, caption=None):
        if not member or member not in archive.namelist():
            issues.append("book_external_or_missing_image")
            return
        try:
            with Image.open(io.BytesIO(archive.read(member))) as source:
                if source.format not in {"PNG", "JPEG", "WEBP"}:
                    raise ValueError
                regions = page_image_regions(*source.size)
                source.verify()
        except (ValueError, OSError, Image.DecompressionBombError):
            issues.append("book_image_conversion_pending")
            return
        for region in regions:
            page(
                member,
                method="none",
                requires_ocr=True,
                reason_code="book_image_ocr",
                region=region,
                parent_part=parent,
                caption=caption,
            )
        issues.append("book_image_ocr_pending")

    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            epub._validate_epub_archive(archive, fmt)
            if fmt == "pptx":
                if "ppt/presentation.xml" not in archive.namelist():
                    raise ValueError
                for index, member in enumerate(slides.ordered_pptx_slide_members(archive), 1):
                    root = ET.fromstring(archive.read(member))
                    ns = {
                        "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
                        "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
                    }
                    title = next(
                        (
                            "".join(sp.itertext()).strip()
                            for sp in root.findall(".//p:sp", ns)
                            if any(
                                ph.get("type") in {"title", "ctrTitle"}
                                for ph in sp.findall(".//p:ph", ns)
                            )
                            and "".join(sp.itertext()).strip()
                        ),
                        f"第 {index} 张幻灯片",
                    )
                    number = page(member)
                    for p in root.findall(".//a:p", ns):
                        text = "".join(
                            t.text or "" if t.tag.endswith("}t") else "\n"
                            for t in p.iter()
                            if t.tag in {f"{{{ns['a']}}}t", f"{{{ns['a']}}}br"}
                        )
                        if text.strip():
                            blocks.append(
                                dict(
                                    kind="heading" if text == title else "paragraph",
                                    section_path=[title],
                                    text=text,
                                    source_page=number,
                                )
                            )
                    rel_member = posixpath.join(
                        posixpath.dirname(member), "_rels", posixpath.basename(member) + ".rels"
                    )
                    rels = slides._office_rels(archive, rel_member)
                    for pic in root.findall(".//p:pic", ns):
                        props = pic.find(".//p:cNvPr", ns)
                        caption = props.get("descr") if props is not None else None
                        for blip in pic.findall(".//a:blip", ns):
                            rid = blip.get(
                                "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"
                            )
                            image(archive, rels.get(rid, "").lstrip("/"), member, caption)
            else:
                if epub._epub_open_package(archive, "book.epub")[2] is None:
                    raise ValueError
                members = epub._epub_content_files(archive, "book.epub")
                outline = epub._epub_package_navigation(archive, "book.epub", members)
                titles = {(item.source_href, item.source_anchor): item.title for item in outline}
                for member in members:
                    xml = etree.fromstring(
                        archive.read(member),
                        parser=etree.XMLParser(
                            resolve_entities=False,
                            no_network=True,
                            load_dtd=False,
                        ),
                    )
                    title = titles.get((member, "")) or next(
                        (
                            "".join(e.itertext()).strip()
                            for e in xml.iter()
                            if isinstance(e.tag, str)
                            and etree.QName(e).localname in {"title", "h1"}
                            and "".join(e.itertext()).strip()
                        ),
                        member,
                    )
                    current = page(member)
                    reader = HtmlText(main_content=True)
                    reader.path = [title]

                    def walk(el, reader=reader, member=member, title=title):
                        nonlocal current
                        if not isinstance(el.tag, str):
                            return
                        tag = etree.QName(el).localname
                        if tag in {"head", "script", "style", "nav", "iframe"}:
                            return
                        anchor = el.get("id")
                        if anchor and (member, anchor) in titles:
                            reader.flush()
                            current = page(f"{member}#{anchor}")
                            reader.path = [title, titles[(member, anchor)]]
                        start = len(reader.blocks)
                        reader.handle_starttag(tag, list(el.attrib.items()))
                        if tag == "img":
                            image(
                                archive,
                                _part(member, el.get("src", "")),
                                pages[current - 1]["original_part"],
                                el.get("alt"),
                            )
                        if el.text:
                            reader.handle_data(el.text)
                        for child in el:
                            walk(child)
                            if child.tail:
                                reader.handle_data(child.tail)
                        reader.handle_endtag(tag)
                        for block in reader.blocks[start:]:
                            block.setdefault("source_page", current)

                    walk(xml)
                    reader.flush()
                    for block in reader.blocks:
                        block.setdefault("source_page", current)
                    blocks.extend(reader.blocks)
                    for region in reader.unresolved_regions:
                        if region["kind"] != "img":
                            unseen.append({**region, "ordinal": len(unseen)})
                            issues.append("book_nontext_content_pending")
    except (
        zipfile.BadZipFile,
        KeyError,
        ValueError,
        RuntimeError,
        ET.ParseError,
        etree.XMLSyntaxError,
        DefusedXmlException,
        epub.DocumentExtractionError,
    ) as exc:
        raise BusinessError(
            "material_format_mismatch", "Publication is unreadable or exceeds its limits."
        ) from exc
    signature = ParserSignature.build(fmt, "dt-122cd984", {"source_parts": 1})
    return _assemble(
        blocks,
        pages=pages,
        issues=issues + ([] if blocks else ["empty_body"]),
        unresolved_regions=unseen,
        parser_version=f"{fmt}.{signature.hash()}",
        complete=True,
    )


def render_book_image(content, fmt, number):
    pages = parse_book(content, fmt)["pages"]
    if not 0 < number <= len(pages) or not pages[number - 1]["requires_ocr"]:
        raise BusinessError("material_page_limit", "This publication part is not an image.")
    part = pages[number - 1]
    with (
        zipfile.ZipFile(io.BytesIO(content)) as archive,
        Image.open(io.BytesIO(archive.read(part["original_part"]))) as img,
    ):
        with img.crop(part["region"]).convert("RGB") as crop:
            output = io.BytesIO()
            crop.save(output, format="PNG")
    return {"image": base64.b64encode(output.getvalue()).decode("ascii")}
