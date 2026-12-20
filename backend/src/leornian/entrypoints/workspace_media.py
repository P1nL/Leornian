"""Course-owned image and video requests using the workspace catalog."""

import asyncio
import os
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from deeptutor.modules.catalog import contribution_enabled
from deeptutor.services.config.provider_runtime import (
    get_model_catalog_service,
    resolve_imagegen_runtime_config,
    resolve_videogen_runtime_config,
)
from deeptutor.services.imagegen import generate_image
from deeptutor.services.llm.metrics import TurnUsage, current_usage
from deeptutor.services.settings.interface_settings import get_enabled_optional_tools
from deeptutor.services.videogen import generate_video
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from leornian.modules.identity.application import Identity
from leornian.modules.identity.infrastructure import PgIdentityStore

instance = str(uuid4())
running: set[asyncio.Task] = set()
types = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
    "image/gif": "gif",
    "video/mp4": "mp4",
    "video/webm": "webm",
    "video/quicktime": "mov",
}


def directory():
    path = Path(os.environ["DEEPTUTOR_HOME"]) / "course-media"
    path.mkdir(parents=True, exist_ok=True)
    return path


def db():
    conn = sqlite3.connect(directory() / "requests.sqlite")
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE IF NOT EXISTS request(
        id TEXT PRIMARY KEY, actor TEXT NOT NULL, course TEXT NOT NULL, kind TEXT NOT NULL,
        prompt TEXT NOT NULL, state TEXT NOT NULL, instance TEXT NOT NULL, mime TEXT,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')))""")
    return conn


class Generate(BaseModel):
    id: UUID
    kind: Literal["imagegen", "videogen"]
    prompt: str = Field(min_length=1, max_length=3000)


def view(row):
    # A restarted process cannot know if a provider completed its original dispatch.
    state = "unknown" if row["state"] == "running" and row["instance"] != instance else row["state"]
    return {k: row[k] for k in ("id", "kind", "prompt", "created_at")} | {"state": state}


async def render(data, catalog):
    state, mime = "unknown", None
    token = current_usage.set(TurnUsage(source="mastery", turn_id=str(data.id)))
    try:
        if data.kind == "imagegen":
            result = await generate_image(data.prompt, catalog=catalog, n=1)
            content, mime = result[0]
        else:
            content, mime = await generate_video(data.prompt, catalog=catalog)
        mime = mime.partition(";")[0].strip().lower()
        if (
            not content
            or mime not in types
            or not mime.startswith("image/" if data.kind == "imagegen" else "video/")
        ):
            raise ValueError("No usable media in provider response.")
        (directory() / f"{data.id}.{types[mime]}").write_bytes(content)
        state = "ready"
    finally:
        current_usage.reset(token)
        with closing(db()) as conn, conn:
            conn.execute(
                "UPDATE request SET state=?,mime=? WHERE id=?",
                (state, mime if state == "ready" else None, str(data.id)),
            )


def finished(task):
    running.discard(task)
    if not task.cancelled():
        task.exception()  # A provider error is represented by the durable receipt.


def usage(actor: UUID, year: int, zone: str = "UTC"):
    try:
        local = ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError):
        raise HTTPException(422, "无效时区。") from None
    with closing(db()) as conn:
        counts = {"imagegen": 0, "videogen": 0, "ready": 0, "unknown": 0, "running": 0}
        for row in conn.execute(
            "SELECT kind,created_at,state,instance FROM request WHERE actor=?", (str(actor),)
        ):
            if datetime.fromisoformat(row["created_at"]).astimezone(local).year == year:
                state = row["state"]
                if state == "running" and row["instance"] != instance:
                    state = "unknown"
                counts[row["kind"]] += 1
                counts[state] += 1
        return counts


def list_requests(actor: UUID, course: UUID):
    with closing(db()) as conn:
        return [
            view(r)
            for r in conn.execute(
                "SELECT * FROM request WHERE actor=? AND course=? "
                "ORDER BY created_at DESC,rowid DESC",
                (str(actor), str(course)),
            )
        ]


async def start(actor: UUID, course: UUID, data: Generate):
    actor_id, course_id, key = str(actor), str(course), str(data.id)
    if not data.prompt.strip():
        raise HTTPException(422, "请填写生成说明。")
    with closing(db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM request WHERE id=?", (key,)).fetchone()
        if row:
            if (row["actor"], row["course"], row["kind"], row["prompt"]) != (
                actor_id,
                course_id,
                data.kind,
                data.prompt,
            ):
                raise HTTPException(409, "原请求与本次内容不符。")
            return view(row)
        if (
            not contribution_enabled("tools", data.kind)
            or data.kind not in get_enabled_optional_tools()
        ):
            raise HTTPException(409, "请先在「工具」中启用对应的生成工具。")
        try:
            resolver = (
                resolve_imagegen_runtime_config
                if data.kind == "imagegen"
                else resolve_videogen_runtime_config
            )
            catalog = get_model_catalog_service().load()
            cfg = resolver(catalog=catalog)
            if not cfg.api_key:
                raise ValueError("No generation credential")
        except ValueError:
            raise HTTPException(409, "请先在「多模态生成」中配置并选用对应服务。") from None
        conn.execute(
            "INSERT INTO request(id,actor,course,kind,prompt,state,instance) "
            "VALUES(?,?,?,?,?,'running',?)",
            (key, actor_id, course_id, data.kind, data.prompt, instance),
        )
        record = view(conn.execute("SELECT * FROM request WHERE id=?", (key,)).fetchone())
    work = asyncio.create_task(render(data, catalog))
    running.add(work)
    work.add_done_callback(finished)
    return record


def content(actor: UUID, course: UUID, key: UUID):
    with closing(db()) as conn:
        row = conn.execute(
            "SELECT mime FROM request WHERE actor=? AND course=? AND id=? AND state='ready'",
            (str(actor), str(course), str(key)),
        ).fetchone()
    if not row:
        raise HTTPException(404)
    return FileResponse(
        directory() / f"{key}.{types[row['mime']]}",
        media_type=row["mime"],
        headers={"Cache-Control": "private, no-store"},
    )


def install_media(app, database, bearer, tutor):
    router = APIRouter(prefix="/v1/course-media", include_in_schema=False)
    token_type = Annotated[str, Depends(bearer)]

    def authorize_actor(actor: UUID, token: token_type):
        with database.transaction(snapshot=True) as connection:
            current = Identity(PgIdentityStore(connection)).authenticate(token)
        if current.id != actor:
            raise HTTPException(404, "找不到生成记录。")

    actor_access = Depends(authorize_actor)

    def authorize_course(course: UUID, token: token_type, _actor=actor_access):
        tutor.course_record(token, course)

    course_scope = [Depends(authorize_course)]
    router.add_api_route("/usage/{actor}/year", usage, dependencies=[Depends(authorize_actor)])
    router.add_api_route("/{actor}/{course}", list_requests, dependencies=course_scope)
    router.add_api_route(
        "/{actor}/{course}",
        start,
        methods=["POST"],
        status_code=202,
        dependencies=course_scope,
    )
    router.add_api_route("/{actor}/{course}/{key}/content", content, dependencies=course_scope)
    app.include_router(router)
