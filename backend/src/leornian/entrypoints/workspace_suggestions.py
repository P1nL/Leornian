"""Keep workspace navigation and the composer independent of model availability."""

import asyncio
import json
import time
from hashlib import sha256

import httpx
from fastapi import Header

from leornian.agent_runtime.dialogue import DialogueTurn
from leornian.agent_runtime.gateway import DeliveryUnknown, ModelProtocolError
from leornian.bootstrap.chat_starters import request_starter, starter_titles
from leornian.shared_kernel.errors import BusinessError


async def _scope(database, settings):
    from deeptutor.multi_user.context import get_current_user
    from deeptutor.multi_user.models import LOCAL_ADMIN_ID
    from deeptutor.services import suggestions
    from deeptutor.services.session import get_session_store
    from deeptutor.services.workspace.context import current_workspace_id

    principal = get_current_user().id
    if principal != LOCAL_ADMIN_ID:
        return None
    workspace = current_workspace_id() or ""
    recent = await get_session_store().list_sessions(
        limit=suggestions._trace_count(), workspace_id=workspace,
    )
    titles = {}
    for row in recent:
        prefs = row.get("preferences") or {}
        title = " ".join((row.get("title") or "").split())[:80]
        if (title and title != "New conversation"
                and not any(prefs.get(key) for key in (
                    "archived", "note_document_id", "reading_workspace_id", "parent_session_id",
                    "book_id", "partner_discussion_group_id", "consult_partner_id",
                )) and prefs.get("session_kind") in {None, "", "chat"}):
            titles[row["session_id"]] = title
    owner, allowed = await asyncio.to_thread(starter_titles, database, settings, principal, titles)
    if not allowed:
        return None
    lang = suggestions._output_language()
    scope = json.dumps([principal, str(owner), workspace, lang, allowed], sort_keys=True)
    return principal, owner, allowed, lang, "starters:" + sha256(scope.encode()).hexdigest()


def _payload(status, revision="", items=()):
    return {"status": status, "revision": revision, "stale": status == "working",
            "suggestions": [item.to_dict() for item in items]}


async def starters(database, settings, *, refresh=False, revision=""):
    from deeptutor.services import suggestions

    try:
        scope = await _scope(database, settings)
    except BusinessError:
        return _payload("no-material")
    if not scope:
        return _payload("no-material")
    principal, owner, titles, lang, key = scope
    latest = await asyncio.to_thread(DialogueTurn.latest, database, principal, key)
    if latest and latest["status"] == "running" and latest["expired"]:
        await asyncio.to_thread(DialogueTurn(database, latest["id"]).finish, "failed")
        latest = await asyncio.to_thread(DialogueTurn.latest, database, principal, key)
    current = str(latest["id"]) if latest else key
    if latest and latest["status"] in {"running", "blocked_unknown"}:
        return _payload("working" if latest["status"] == "running" else "unknown", current)
    cached = suggestions._load()
    if not cached or cached.fingerprint != key or cached.language != lang:
        cached = None
    if not refresh or (revision or key) != current:
        if cached:
            return _payload("ready", current, cached.suggestions)
        return _payload("idle", current)
    try:
        turn = await asyncio.to_thread(
            DialogueTurn.start, database, principal, key, current, "chat_starters",
        )
    except BusinessError as error:
        if error.code != "idempotency_conflict":
            raise
        return await starters(database, settings)
    status = "failed"
    try:
        previous = cached.suggestions[0].label if cached and cached.suggestions else ""
        raw = await asyncio.to_thread(
            request_starter, database, settings, principal, owner, titles, lang, previous, turn,
        )
        items = suggestions._sanitize(raw, lang) if raw else ()
        if await _scope(database, settings) != scope:
            return _payload("no-material")
        if items:
            suggestions._save(suggestions.SuggestionSet(items, lang, time.time(), key))
            status = "succeeded"
            return _payload("ready", str(turn.id), items)
    except BusinessError as error:
        if error.code != "model_unavailable" or await _scope(database, settings) != scope:
            return _payload("no-material")
        title = next(iter(titles.values()))
        prompt = (f"请用一个新例子解释「{title}」的关键思路。" if lang.startswith("zh")
                  else f"Explain the key idea behind “{title}” with a new example.")
        return _payload("local", str(turn.id), [suggestions.Suggestion(title, prompt)])
    except (DeliveryUnknown, ModelProtocolError, httpx.HTTPError, TimeoutError, OSError):
        pass
    finally:
        await asyncio.shield(asyncio.to_thread(turn.finish, status))
    latest = await asyncio.to_thread(DialogueTurn.latest, database, principal, key)
    return _payload("unknown" if latest["status"] == "blocked_unknown" else "error", str(turn.id))


def install_starter_routes(app, database, settings, dependencies):
    path = "/api/dashboard/suggestions"

    @app.get(path, dependencies=dependencies, include_in_schema=False)
    async def read():
        return await starters(database, settings)

    @app.post(path + "/refresh", dependencies=dependencies, include_in_schema=False)
    async def refresh(x_starter_revision: str = Header(default="")):
        return await starters(database, settings, refresh=True, revision=x_starter_revision)

    return path, path + "/refresh"


async def local_hint(session_id):
    from deeptutor.services import chat_hints
    from deeptutor.services.settings.starter_settings import ask_hint_enabled

    hint = ""
    if ask_hint_enabled():
        material = await chat_hints._collect(session_id)
        if material and material.transcript[-1][0] == "assistant":
            text = material.transcript[-1][1].rstrip()
            if text.endswith(("?", "？")):
                hint = ("先给我一点提示" if chat_hints._response_language().startswith("zh")
                        else "Could I have a hint first?")
    return chat_hints.AskHint(hint, session_id, time.time()).to_dict()


async def local_title(runtime, *, execution, session_id, ui_language):
    from deeptutor.core.stream import StreamEvent, StreamEventType

    session = await runtime.store.get_session(session_id)
    if not session or str(session.get("title") or "").strip() not in {"", "New conversation"}:
        return
    messages = await runtime.store.get_messages(session_id)
    first = next((m["content"] for m in messages if m["role"] == "user" and m["content"]), "")
    text = " ".join(first.split())
    if not text or not any(m["role"] == "assistant" and m["content"] for m in messages):
        return
    title = text[:50] + ("…" if len(text) > 50 else "")
    await runtime.store.update_session_title(session_id, title)
    await runtime._publish_live_event(execution, StreamEvent(
        type=StreamEventType.SESSION_META, source="turn_runtime", stage="title",
        content=title, metadata={"title": title, "session_id": session_id},
    ))


def install_workspace_suggestions():
    from deeptutor.services import chat_hints, mastery_hints, reading_hints
    from deeptutor.services.session.turns.title_service import SessionTitleService
    from deeptutor.services.settings.starter_settings import ask_hint_enabled

    async def reading_hint(workspace_id, session_id="", locator=None, selection=""):
        hint = ""
        if ask_hint_enabled():
            zh = reading_hints._response_language().startswith("zh")
            if selection:
                hint = "这段话的依据是什么？" if zh else "What supports this passage?"
            else:
                hint = "这一页的主要观点是什么？" if zh else "What is the main idea on this page?"
        return reading_hints.AskHint(hint, "", time.time()).to_dict()

    async def mastery_hint(path_id, session_id=""):
        hint = ""
        if ask_hint_enabled():
            zh = reading_hints._response_language().startswith("zh")
            hint = "可以换个例子解释吗？" if zh else "Could you explain with another example?"
        return mastery_hints.AskHint(hint, "", time.time()).to_dict()

    reading_hints.get_ask_hint = reading_hint
    mastery_hints.get_ask_hint = mastery_hint
    chat_hints.get_ask_hint = local_hint
    SessionTitleService._maybe_generate_session_title = local_title
