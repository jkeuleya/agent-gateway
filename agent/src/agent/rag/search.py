"""The `search_docs` tool: run by the agent itself, not the gateway (ADR 0002)."""

import asyncio
import json
import logging
from collections.abc import Sequence

from agent.llm import ToolCall, ToolResult, ToolSpec
from agent.loop import RunIO
from agent.rag.chunking import Chunk
from agent.rag.embedding import Embedder
from agent.rag.store import ChunkStore

log = logging.getLogger(__name__)

SEARCH_LIMIT = 5

SEARCH_TOOL = ToolSpec(
    name="search_docs",
    description=(
        "Search the agent-gateway project documentation (README, architecture,"
        " design decisions). Use it for any question about the project, and"
        " cite the source file of each passage you rely on."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "What to look for."}
        },
        "required": ["query"],
    },
)


class Retriever:
    """Finds the chunks closest to a query. Shared by all runs."""

    def __init__(
        self, embedder: Embedder, store: ChunkStore, limit: int = SEARCH_LIMIT
    ) -> None:
        self._embedder = embedder
        self._store = store
        self._limit = limit

    async def search(self, query: str) -> list[Chunk]:
        # Embedding is CPU-bound: keep it off the event loop.
        embedding = await asyncio.to_thread(self._embedder.embed_query, query)
        return [hit.chunk for hit in await self._store.search(embedding, self._limit)]


class SearchingIO:
    """`RunIO` for one run: answers `search_docs` calls locally, forwards
    every other call to the wrapped IO, and remembers what it retrieved."""

    def __init__(self, inner: RunIO, retriever: Retriever) -> None:
        self._inner = inner
        self._retriever = retriever
        self.citations: list[Chunk] = []

    async def send_text(self, text: str) -> None:
        await self._inner.send_text(text)

    async def run_tools(self, calls: Sequence[ToolCall]) -> list[ToolResult]:
        searches = [c for c in calls if c.name == SEARCH_TOOL.name]
        forwarded = [c for c in calls if c.name != SEARCH_TOOL.name]

        async def run_forwarded() -> list[ToolResult]:
            return await self._inner.run_tools(forwarded) if forwarded else []

        # Local searches run while the gateway runs the other tools.
        forwarded_results, *search_results = await asyncio.gather(
            run_forwarded(), *(self._search(c) for c in searches)
        )
        by_id = {r.call_id: r for r in [*forwarded_results, *search_results]}
        return [by_id[c.id] for c in calls]

    async def _search(self, call: ToolCall) -> ToolResult:
        query = call.arguments.get("query")
        if not isinstance(query, str) or not query.strip():
            return ToolResult(call.id, '"query must be a non-empty string"', True)
        try:
            chunks = await self._retriever.search(query)
        except Exception:
            # A failed search is a tool error the LLM can react to, not a crash.
            log.exception("search_docs failed")
            return ToolResult(call.id, '"documentation search is unavailable"', True)
        log.info("search_docs: %d passage(s) found", len(chunks))
        for chunk in chunks:
            if chunk not in self.citations:
                self.citations.append(chunk)
        passages = [
            {"source": c.source, "section": c.heading, "text": c.text} for c in chunks
        ]
        return ToolResult(call.id, json.dumps(passages))
