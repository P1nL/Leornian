import httpx
from deeptutor.core.tool_protocol import ToolResult
from deeptutor.services.fetch import resolve_fetch_backend
from deeptutor.tools.builtin import WebFetchTool
from deeptutor.tools.web_fetch import DEFAULT_MAX_CHARS, fetch_url_as_markdown


def reject_local_fetch(**_options):
    raise httpx.RequestError(
        "Remote page retrieval is unavailable. Use web_search for links instead."
    )


class WorkspaceWebFetchTool(WebFetchTool):
    async def execute(self, **kwargs):
        url = str(kwargs.get("url") or "").strip()
        if not url:
            return ToolResult(content="Error: url is required.", success=False)
        backend = resolve_fetch_backend()
        if backend == "local":
            return ToolResult(
                content="No remote page reader is enabled. Use web_search for links instead.",
                success=False,
                metadata={"url": url},
            )
        try:
            max_chars = int(kwargs.get("max_chars") or DEFAULT_MAX_CHARS)
        except (TypeError, ValueError):
            max_chars = DEFAULT_MAX_CHARS
        outcome = await fetch_url_as_markdown(
            url, max_chars=max_chars, backend=backend, client_factory=reject_local_fetch,
        )
        if not outcome.ok:
            return ToolResult(
                content=outcome.error or "Fetch failed.",
                success=False,
                metadata={"url": url},
            )
        return ToolResult(
            content=outcome.markdown,
            sources=[{"type": "web", "url": outcome.url, "title": outcome.title}],
            metadata={
                "url": outcome.url,
                "title": outcome.title,
                "char_count": len(outcome.markdown),
                "truncated": outcome.truncated,
            },
        )
