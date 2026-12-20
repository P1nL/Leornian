"""Read only the local knowledge bases attached to this ordinary workspace turn."""

import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass, field, replace
from functools import wraps

from leornian.modules.knowledge.local_research import LocalResearch
from leornian.shared_kernel.errors import BusinessError

_selected = ContextVar("leornian_selected_knowledge", default=None)


@dataclass
class _Turn:
    names: frozenset[str]
    research: LocalResearch = field(default_factory=LocalResearch)
    cited: dict = field(default_factory=dict)
    locks: dict = field(default_factory=dict)
    responses: dict = field(default_factory=dict)


@contextmanager
def selected_knowledge(pipeline, context):
    if context.active_capability not in (None, "", "chat") or pipeline._is_partner_turn(context):
        yield
        return
    names = frozenset(pipeline._coexisting_rag_kbs(context))
    token = _selected.set(_Turn(names) if names else None)
    try:
        yield
    finally:
        _selected.reset(token)


def verify_selected_knowledge():
    """Called in the dispatch transaction, including follow-up calls in the same turn."""
    turn = _selected.get()
    if not turn or not turn.cited:
        return
    from deeptutor.multi_user.knowledge_access import resolve_kb_document_path
    from deeptutor.services.rag.source_pages import source_digest

    for (name, key), (path, digest) in list(turn.cited.items()):
        current = resolve_kb_document_path(name, key)
        if current != path or source_digest(current) != digest:
            raise BusinessError("source_not_current", "所选知识库原件或使用权限已变更。")


def _channel(name):
    from deeptutor.multi_user.knowledge_access import resolve_kb_metadata
    from deeptutor.services.rag.embedding_binding import (
        binding_status,
        default_selection,
        uses_bound_embedding,
    )

    entry = resolve_kb_metadata(name)
    if not entry or not uses_bound_embedding(entry):
        return None
    if entry.get("needs_reindex") or entry.get("embedding_mismatch"):
        return "local"
    selection = entry.get("embedding_selection") or default_selection()
    if not selection:
        return "local"
    status, _ = binding_status({**entry, "embedding_selection": selection})
    if status != "ready":
        return "local"
    return (
        entry.get("rag_provider"), selection["profile_id"], selection["model_id"],
        entry.get("last_updated"), entry.get("last_indexed_at"),
    )


def _cached_pages(digest, requested):
    from deeptutor.services.parsing import cache, get_parse_service
    from deeptutor.services.parsing.engines.factory import get_parser
    from deeptutor.services.path_service import get_path_service

    try:
        parser = get_parser(get_parse_service().active_engine())
        signature = parser.signature(parser.resolve_config()).hash()
        root = get_path_service().get_parse_cache_root()
        hit = cache.lookup(root, digest[:16], signature)
        if not hit:
            return {}
        _, rows, _ = cache.load_ir(hit)
    except (ImportError, OSError, RuntimeError, ValueError):
        return {}
    pages = {}
    for row in rows or ():
        if not isinstance(row, dict):
            continue
        number = row.get("page_idx", row.get("page_index"))
        text = row.get("text")
        if (
            type(number) is int and number + 1 in requested
            and isinstance(text, str) and text.strip()
        ):
            pages.setdefault(number + 1, []).append(text)
    return pages


def _lookup(turn, name, query, requested, limit):
    from deeptutor.multi_user.knowledge_access import (
        resolve_for_rag,
        resolve_kb_document_path,
        resolve_kb_manifest,
    )
    from deeptutor.services.rag.kb_paths import resolve_kb_dir
    from deeptutor.services.rag.source_pages import SourceRef, public_source
    from deeptutor.services.rag.source_visuals import source_file

    resource = resolve_for_rag(name)
    if resource is None:
        raise BusinessError("source_not_current", "所选知识库不可用。")
    directory = resolve_kb_dir(resource.base_dir, resource.name)
    if requested is not None:
        if not isinstance(requested, (tuple, list)) or not all(
            isinstance(key, str) and key.strip() for key in requested
        ):
            raise BusinessError("precondition_failed", "需要明确的知识库文件路径。")
        keys = list(dict.fromkeys(requested))
        partial = False
    else:
        manifest = resolve_kb_manifest(name)
        if not manifest or manifest.unavailable:
            raise BusinessError("source_not_current", "所选知识库目录不可读取。")
        keys = [item.name for item in manifest.documents]
        partial = manifest.total > len(keys)

    def read(key, max_bytes):
        path = resolve_kb_document_path(name, key)
        if not path or source_file(directory, key).resolve() != path:
            return None
        if path.stat().st_size > max_bytes:
            return None
        with path.open("rb") as stream:
            return stream.read(max_bytes + 1)

    hits, incomplete = turn.research.search(
        query, keys, read=read, cached_pages=_cached_pages, limit=limit,
    )
    partial |= incomplete
    sources, passages = [], []
    for hit in hits:
        key = hit.key
        path = resolve_kb_document_path(name, key)
        if not path or source_file(directory, key).resolve() != path:
            raise BusinessError("source_not_current", "所选知识库原件已变更。")
        frozen = (path, hit.digest)
        if turn.cited.setdefault((name, key), frozen) != frozen:
            raise BusinessError("source_not_current", "所选知识库原件已变更。")
        item = {
            "source": key, "document_key": key, "title": key,
            "content": hit.text, "source_hash": hit.digest, "section_path": hit.section,
            "block_start": hit.start, "block_end": hit.start + len(hit.text),
        }
        if path.suffix.lower() == ".pdf" and hit.page is not None:
            item.update(public_source(SourceRef(
                kb_ref=name, document_key=key, source_digest=hit.digest, page_index=hit.page - 1,
            )))
        sources.append(item)
        passages.append(f"{item['title']}\n{item['content']}")
    verify_selected_knowledge()
    if partial and not passages:
        return {
            "query": query, "provider": "leornian-local", "sources": [], "content": "",
            "error_type": "partial_source_unavailable",
            "answer": "已读取的部分没有匹配原文。可指定文件、章节或页码进一步核对。",
        }
    if partial:
        passages.insert(0, "以下证据仅覆盖已读取的部分。")
    return {
        "query": query, "provider": "leornian-local", "sources": sources,
        "content": "\n\n".join(passages), "partial": partial,
    }


def _remember_sources(turn, name, result):
    from deeptutor.multi_user.knowledge_access import resolve_kb_document_path
    from deeptutor.services.rag.source_pages import source_digest

    sources = result.get("sources")
    if not sources or result.get("error_type"):
        return False
    checked = {}
    for item in sources:
        if not isinstance(item, dict):
            return False
        ref = item.get("source_ref") or {}
        if not isinstance(ref, dict):
            return False
        key = ref.get("document_key") or item.get("document_key") or item.get("source")
        if not isinstance(key, str) or not key:
            return False
        path = resolve_kb_document_path(name, key)
        if not path:
            return False
        if (name, key) not in checked:
            checked[name, key] = (path, source_digest(path))
        expected = ref.get("source_digest") or item.get("source_hash")
        if expected and expected != checked[name, key][1]:
            raise BusinessError("source_not_current", "所选知识库原件已变更。")
    for identity, source in checked.items():
        if turn.cited.setdefault(identity, source) != source:
            raise BusinessError("source_not_current", "所选知识库原件已变更。")
    return True


def install_workspace_knowledge():
    from deeptutor.capabilities.setup import binding
    from deeptutor.tools import rag_tool

    original = rag_tool.rag_search
    if getattr(original, "leornian_local", False):
        return
    original_gaps = binding.setup_gaps

    @wraps(original_gaps)
    def setup_gaps():
        # Leornian can read selected originals without a semantic index. The setup
        # capability still describes the optional upgrade when explicitly requested.
        return tuple(
            replace(
                gap, blocking=False,
                remedy="Optional for semantic search. Authorized local text lookup is available.",
            ) if gap.key == "catalog.embedding" else gap for gap in original_gaps()
        )

    binding.setup_gaps = setup_gaps

    @wraps(original)
    async def search(query, kb_name, provider=None, kb_base_dir=None, event_sink=None, **kwargs):
        turn = _selected.get()
        if (
            turn and kb_name in turn.names and not provider and not kb_base_dir
            and isinstance(query, str) and query.strip()
        ):
            async with turn.locks.setdefault(kb_name, asyncio.Lock()):
                channel = await asyncio.to_thread(_channel, kb_name)
                if channel is not None:
                    keys = kwargs.get("document_keys")
                    if channel != "local":
                        scope = tuple(keys) if keys is not None else None
                        identity = (kb_name, query, channel, scope, kwargs.get("top_k"))
                        reusable = (
                            set(kwargs) <= {"mode", "top_k", "document_keys"}
                            and kwargs.get("mode", "hybrid") == "hybrid"
                        )
                        if reusable and identity in turn.responses:
                            await asyncio.to_thread(verify_selected_knowledge)
                            return deepcopy(turn.responses[identity])
                        result = await original(query, kb_name, event_sink=event_sink, **kwargs)
                        if not result.get("needs_reindex") and (
                            result.get("error_type") != "embedding_binding_unavailable"
                        ):
                            if reusable and await asyncio.to_thread(
                                _remember_sources, turn, kb_name, result
                            ):
                                if len(turn.responses) >= 8:
                                    turn.responses.pop(next(iter(turn.responses)))
                                turn.responses[identity] = deepcopy(result)
                            return result
                    return await asyncio.to_thread(
                        _lookup, turn, kb_name, query, keys,
                        min(10, max(1, int(kwargs.get("top_k") or 5))),
                    )
        return await original(
            query, kb_name, provider=provider, kb_base_dir=kb_base_dir,
            event_sink=event_sink, **kwargs,
        )

    search.leornian_local = True
    rag_tool.rag_search = search
