import asyncio
import os
import re
from typing import Annotated
from urllib.parse import unquote, urlsplit
from uuid import UUID

from fastapi import Depends, Response

from leornian.bootstrap.dialogue import DialogueWorkflow
from leornian.modules.knowledge.retrieval_contracts import MaterialEvidence
from leornian.modules.tutor.contracts import (
    OriginAttachment,
    OriginMessage,
    StudyTransition,
    TransitionReceipt,
)
from leornian.modules.tutor.message_blocks import StudyBlock, message_blocks
from leornian.shared_kernel.errors import BusinessError


async def ordinary_store(session_id):
    from deeptutor.multi_user.context import get_current_user
    from deeptutor.multi_user.models import LOCAL_ADMIN_ID
    from deeptutor.services.session import get_session_store

    if get_current_user().id != LOCAL_ADMIN_ID:
        raise BusinessError("not_found", "当前学习身份无法访问原对话。")
    store = get_session_store()
    session = await store.get_session(session_id)
    preferences = (session or {}).get("preferences") or {}
    if (not session or preferences.get("session_kind") not in {None, "", "chat"}
            or preferences.get("workspace_mode") in {
                "immersive_reading", "immersive_watching", "mastery_path",
            } or any(preferences.get(field) for field in (
                "parent_session_id", "note_document_id", "book_id", "reading_workspace_id",
                "partner_discussion_group_id", "consult_partner_id",
            ))):
        raise BusinessError("not_found", "原对话已不可用。")
    # get_session also reads the recycle bin. Only a restored chat may supply context again.
    offset = 0
    while True:
        deleted = await store.list_deleted_sessions(limit=100, offset=offset)
        if any(row.get("session_id", row.get("id")) == session_id for row in deleted):
            raise BusinessError("not_found", "原对话已删除。")
        if len(deleted) < 100:
            return store
        offset += len(deleted)


async def source_branch(source):
    store = await ordinary_store(source.session_id)
    path = getattr(store, "get_message_path", store.get_messages_for_context)
    rows = await path(source.session_id, leaf_message_id=source.message_id)
    if (not rows or rows[-1]["id"] != source.message_id or rows[-1]["role"] != "assistant"
            or rows[-1].get("capability") not in {None, "", "chat"}):
        raise BusinessError("not_found", "原回复已不可用。")
    return [row for row in rows if row["role"] in {"user", "assistant"}
            and row.get("capability") in {None, "", "chat"} and isinstance(row["content"], str)]


def local_attachments(session_id, row):
    from deeptutor.services.storage import get_attachment_store

    if row["role"] != "user":
        return
    for record in row.get("attachments") or []:
        if not isinstance(record, dict):
            continue
        key = record.get("id")
        url = record.get("url")
        if not (isinstance(key, str) and re.fullmatch(r"[\w-]{1,128}", key)
                and isinstance(url, str) and url.startswith("/files/attachments/")):
            continue
        parts = urlsplit(url).path.split("/")
        if len(parts) != 6 or unquote(parts[3]) != session_id or unquote(parts[4]) != key:
            continue
        name = unquote(parts[5])
        if not name or any(c in name for c in "/\\\0"):
            continue
        path = get_attachment_store().resolve_path(
            session_id=session_id, attachment_id=key, filename=name,
        )
        if not path:
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        if 0 < stat.st_size <= 20_000_000:
            yield OriginAttachment(
                id=key, filename=name, size=stat.st_size, revision=str(stat.st_mtime_ns),
            ), path


def read_attachment(source, rows, message_id, attachment_id, revision):
    for row in rows:
        if row["id"] != message_id:
            continue
        for item, path in local_attachments(source.session_id, row):
            if item.id != attachment_id or item.revision != revision:
                continue
            try:
                with path.open("rb") as stream:
                    data = stream.read(item.size + 1)
                    if (len(data) == item.size
                            and str(os.fstat(stream.fileno()).st_mtime_ns) == revision):
                        return data
            except OSError:
                break
    raise BusinessError("source_not_current", "原对话附件已变化，请重新选择。")


async def source_messages(source, *, attachments=False):
    rows = await source_branch(source)
    messages = []
    for row in rows:
        files = []
        if attachments and row.get("attachments"):
            files = await asyncio.to_thread(list, local_attachments(source.session_id, row))
        messages.append(OriginMessage(
            id=row["id"], role=row["role"], content=row["content"],
            attachments=[item for item, _ in files],
        ))
    return messages


def install_dialogue_routes(app, database, bearer, settings, tutor):
    workflow = DialogueWorkflow(database, settings, tutor)
    token_type = Annotated[str, Depends(bearer)]

    @app.post("/v1/dialogues/learning", response_model=TransitionReceipt)
    async def continue_as_course(data: StudyTransition, token: token_type):
        await asyncio.to_thread(workflow.owner, token)
        messages = await source_messages(data)
        if not messages or messages[-1].id != data.message_id:
            raise BusinessError("not_found", "原回复已不可用。")
        try:
            blocks = message_blocks(messages[-1].content, study=True)
        except ValueError:
            raise BusinessError("invalid_request", "原回复中的学习建议无法核实。") from None
        proposals = [block.goal for block in blocks if isinstance(block, StudyBlock)]
        if proposals and data.goal not in proposals:
            raise BusinessError("stale_version", "学习建议已变化，请重新确认。")
        return await asyncio.to_thread(workflow.transition, token, data, messages)

    @app.get("/v1/conversations/{conversation_id}/origin", response_model=list[OriginMessage])
    async def original_dialogue(conversation_id: UUID, token: token_type):
        origin = await asyncio.to_thread(workflow.origin, token, conversation_id)
        return await source_messages(origin, attachments=True)

    @app.get(
        "/v1/conversations/{conversation_id}/origin/{message_id}/attachments/{attachment_id}",
        response_class=Response,
        responses={200: {"content": {"application/octet-stream": {}}}},
    )
    async def original_attachment(
        conversation_id: UUID, message_id: int, attachment_id: str,
        revision: str, token: token_type,
    ):
        origin = await asyncio.to_thread(workflow.origin, token, conversation_id)
        rows = await source_branch(origin)
        data = await asyncio.to_thread(
            read_attachment, origin, rows, message_id, attachment_id, revision,
        )
        return Response(data, media_type="application/octet-stream", headers={
            "Cache-Control": "private, no-store", "Content-Disposition": "attachment",
        })

    @app.get(
        "/v1/dialogues/{session_id}/runs/{run_id}/passages", response_model=list[MaterialEvidence],
    )
    async def dialogue_passages(session_id: str, run_id: UUID, token: token_type):
        from deeptutor.multi_user.models import LOCAL_ADMIN_ID

        await asyncio.to_thread(workflow.owner, token)
        await ordinary_store(session_id)
        return await asyncio.to_thread(workflow.passages, token, LOCAL_ADMIN_ID, session_id, run_id)
