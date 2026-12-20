"""Keep workspace navigation and the composer independent of model availability."""

import time


async def cached_starters():
    from deeptutor.services import suggestions

    language = suggestions._output_language()
    cached = suggestions._load()
    if cached and cached.language == language:
        return {**cached.to_dict(), "stale": False}
    return {
        "suggestions": [], "language": language, "stale": False,
        "generated_at": 0.0, "fingerprint": "", "status": "idle",
    }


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
    from deeptutor.services import chat_hints, suggestions
    from deeptutor.services.session.turns.title_service import SessionTitleService

    suggestions.get_suggestions = cached_starters
    chat_hints.get_ask_hint = local_hint
    SessionTitleService._maybe_generate_session_title = local_title
