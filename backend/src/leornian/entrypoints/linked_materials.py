"""Read a named external source and submit its original bytes as a course material."""

import argparse
import asyncio
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.parse import quote, urlsplit
from uuid import UUID

import httpx

from leornian.modules.knowledge.file_contracts import FileMaterialInput
from leornian.vendor.deeptutor.ima_envelope import unwrap
from leornian.vendor.deeptutor.kiwix import (
    MAX_ARTICLE_BYTES,
    KiwixClient,
    validate_article_path,
)


def local_address(url):
    u = urlsplit(url)
    if (
        u.scheme not in {"http", "https"}
        or u.hostname not in {"127.0.0.1", "::1", "localhost"}
        or u.username
        or u.password
        or u.query
        or u.fragment
    ):
        raise ValueError("Select a loopback server without embedded credentials")
    return url


async def original_article(client, article):
    path = validate_article_path(article)
    async with client._client() as http:
        raw, mime = await client._get(
            http,
            f"raw/{quote(client.zim_name, safe='')}/content/{quote(path, safe='/')}",
            limit=MAX_ARTICLE_BYTES,
        )
    if mime not in {"text/html", "application/xhtml+xml", "text/plain"} or not raw:
        raise ValueError("This entry has no supported article body")
    return raw, "text" if mime == "text/plain" else "html"


def vault_refs(vault, note):
    """List matching links and tags without importing other notes or following symlinks."""
    base = vault.resolve(strict=True)
    selected = (base / note).resolve(strict=True)
    if not selected.is_relative_to(base) or selected.suffix.lower() != ".md":
        raise ValueError("Select a Markdown note in the vault")
    notes = [
        p
        for p in base.rglob("*.md")
        if not p.is_symlink()
        and p.resolve().is_relative_to(base)
        and not any(part.startswith(".") for part in p.relative_to(base).parts)
    ]
    if selected not in notes or len(notes) > 10000:
        raise ValueError("Choose a smaller visible vault")
    named = sum(p.stem.casefold() == selected.stem.casefold() for p in notes) == 1
    targets = {selected.relative_to(base).with_suffix("").as_posix().casefold()}
    if named:
        targets.add(selected.stem.casefold())
    refs = []
    for f in notes:
        if f.stat().st_size > 2_000_000:
            continue
        text = f.read_text(encoding="utf-8-sig")
        if f == selected:
            tags = sorted(set(re.findall(r"(?<!\w)#([\w/-]+)", text)))
        elif any(
            key.split("|")[0].split("#")[0].removesuffix(".md").casefold() in targets
            for key in re.findall(r"\[\[([^\]\n]+)\]\]", text)
        ):
            refs.append(f.relative_to(base).as_posix())
    return {"backlinks": sorted(refs), "tags": tags if selected.stat().st_size <= 2_000_000 else []}


def margin_object(raw, object_id):
    batch = json.loads(raw)
    rows = batch.get("objects", []) if isinstance(batch, dict) else batch
    if isinstance(batch, dict) and object_id in batch.get("deleted_ids", []):
        raise ValueError("This object was removed in the selected batch")
    selected = [r for r in rows if isinstance(r, dict) and r.get("object_id") == object_id]
    if len(selected) != 1:
        raise ValueError("Select a unique MarginNote object ID from this export")
    item = selected[0]
    text = item.get("excerpt") or item.get("content")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("This object contains no exported text")
    return text.encode("utf-8"), "text"


def ima_note(note_id, client_id, api_key, transport=None):
    with httpx.Client(transport=transport, timeout=15, trust_env=False) as client:
        with client.stream(
            "POST",
            "https://ima.qq.com/openapi/note/v1/get_doc_content",
            headers={"ima-openapi-clientid": client_id, "ima-openapi-apikey": api_key},
            json={"doc_id": note_id, "note_id": note_id, "target_content_format": 0},
        ) as response:
            response.raise_for_status()
            raw = bytearray()
            for part in response.iter_bytes():
                raw.extend(part)
                if len(raw) > 4_000_000:
                    raise ValueError("IMA note is too large")
            data = unwrap(json.loads(raw), status_code=response.status_code)
    if any(data[k] != note_id for k in ("doc_id", "note_id") if k in data):
        raise ValueError("IMA returned another note")
    content = data.get("content")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("IMA returned no note body")
    return content.encode("utf-8"), "text"


def submit(client, args, raw, fmt, title):
    if not raw or len(raw) > 2_000_000:
        raise ValueError("Choose a source up to 2 MB")
    material = FileMaterialInput(
        goal_id=args.goal,
        title=title,
        source_url=args.source_url,
        format=fmt,
        authorized_use=True,
        purposes=args.purpose,
        use_until=args.use_until,
        retain_until=args.retain_until,
    ).model_dump(mode="json")
    digest = hashlib.sha256(raw).hexdigest()
    key = hashlib.sha256((digest + json.dumps(material, sort_keys=True)).encode()).hexdigest()

    def post(route, body, stage):
        return (
            client.post(route, json=body, headers={"Idempotency-Key": f"linked:{stage}:{key}"})
            .raise_for_status()
            .json()
        )

    demand = post(
        "/v1/material-demands",
        {
            "goal_id": str(args.goal),
            "purpose": "reference",
            "scope_mode": "whole_source",
            "required_facets": [],
        },
        "demand",
    )
    root = f"/v1/material-demands/{demand['id']}"
    common = {"expected_demand_revision": demand["revision"]}
    upload = post(
        root + "/uploads",
        {**common, "material": material, "content_digest": digest, "byte_size": len(raw)},
        "upload",
    )
    client.put(
        f"/v1/material-uploads/{upload['id']}/content",
        content=raw,
        headers={"Content-Type": "application/octet-stream"},
    ).raise_for_status()
    return post(root + "/files", {**common, "upload_id": upload["id"]}, "job")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="kind", required=True)
    search = sub.add_parser("kiwix-search")
    article = sub.add_parser("kiwix-import")
    note = sub.add_parser("note")
    mn = sub.add_parser("marginnote")
    ima = sub.add_parser("ima-note")
    vault = sub.add_parser("obsidian-links")
    vault.add_argument("vault", type=Path)
    vault.add_argument("note")
    for cmd in (search, article):
        cmd.add_argument("server", type=local_address)
        cmd.add_argument("archive")
    search.add_argument("query")
    article.add_argument("article")
    for cmd in (note, mn):
        cmd.add_argument("export", type=Path)
    mn.add_argument("object_id")
    ima.add_argument("note_id")
    for cmd in (article, note, mn, ima):
        cmd.add_argument("--goal", required=True, type=UUID)
        cmd.add_argument("--source-url", help="Original public HTTPS locator, if available")
        cmd.add_argument("--title", help="Defaults to the selected source identifier")
        cmd.add_argument("--purpose", nargs="+", required=True)
        cmd.add_argument("--use-until")
        cmd.add_argument("--retain-until")
        cmd.add_argument("--api", default="http://127.0.0.1:8088", type=local_address)
    args = p.parse_args()
    if args.kind == "obsidian-links":
        print(json.dumps(vault_refs(args.vault, args.note), ensure_ascii=False))
        return
    if args.kind.startswith("kiwix"):
        client = KiwixClient(args.server, args.archive)
        if args.kind == "kiwix-search":
            for hit, _ in asyncio.run(client.search(args.query)):
                print(hit.article_path, hit.title)
            return
        raw, fmt = asyncio.run(original_article(client, args.article))
        title = f"Kiwix · {args.archive} / {args.article}"
    elif args.kind == "ima-note":
        raw, fmt = ima_note(args.note_id, os.environ["IMA_CLIENT_ID"], os.environ["IMA_API_KEY"])
        title = "IMA · " + args.note_id
    else:
        if args.export.stat().st_size > 2_000_000:
            raise ValueError("Export exceeds 2 MB")
        raw = args.export.read_bytes()
        title = args.export.name
        if args.kind == "marginnote":
            raw, fmt = margin_object(raw, args.object_id)
            title = f"MarginNote · {title} / {args.object_id}"
        else:
            fmt = {".md": "markdown", ".txt": "text", ".html": "html"}.get(
                args.export.suffix.lower()
            )
            if not fmt:
                raise ValueError("Choose a Markdown, plain text or HTML export")
    with httpx.Client(
        base_url=args.api,
        trust_env=False,
        headers={"Authorization": "Bearer " + os.environ["LEORNIAN_STUDY_TOKEN"]},
    ) as api:
        job = submit(api, args, raw, fmt, args.title or title[:160])
        print(f"Material job {job['id']} ({job['state']})")


if __name__ == "__main__":
    main()
