"""The `search_docs` tool, answered by the agent itself (ADR 0002)."""

import json
from collections.abc import Sequence

from fakes import FakeEmbedder, FakeRetriever

from agent.llm import ToolCall, ToolResult
from agent.rag.chunking import Chunk
from agent.rag.search import Retriever, SearchingIO
from agent.rag.store import Hit

CATS = Chunk("docs/cats.md", "Cats", "# Cats\n\nCats sleep a lot.")
DOGS = Chunk("docs/dogs.md", "Dogs", "# Dogs\n\nDogs bark.")


class RecordingIO:
    """Inner IO standing in for the gateway: answers every call with "ok"."""

    def __init__(self) -> None:
        self.forwarded: list[list[ToolCall]] = []

    async def send_text(self, text: str) -> None:
        pass

    async def run_tools(self, calls: Sequence[ToolCall]) -> list[ToolResult]:
        self.forwarded.append(list(calls))
        return [ToolResult(c.id, '"ok"') for c in calls]


def search(call_id: str, query: object) -> ToolCall:
    return ToolCall(id=call_id, name="search_docs", arguments={"query": query})


async def test_searches_locally_and_forwards_other_calls_in_order() -> None:
    inner = RecordingIO()
    io = SearchingIO(inner, FakeRetriever([CATS]))
    weather = ToolCall(id="w", name="weather", arguments={})

    results = await io.run_tools([search("s", "cats"), weather])

    assert [r.call_id for r in results] == ["s", "w"]
    assert inner.forwarded == [[weather]]
    assert json.loads(results[0].content) == [
        {"source": "docs/cats.md", "section": "Cats", "text": CATS.text}
    ]
    assert not results[0].is_error


async def test_only_searches_do_not_reach_the_gateway() -> None:
    inner = RecordingIO()
    io = SearchingIO(inner, FakeRetriever([CATS]))

    await io.run_tools([search("s", "cats")])

    assert inner.forwarded == []


async def test_citations_are_deduplicated_across_searches() -> None:
    retriever = FakeRetriever([CATS, DOGS])
    io = SearchingIO(RecordingIO(), retriever)

    await io.run_tools([search("a", "cats")])
    await io.run_tools([search("b", "dogs")])

    assert io.citations == [CATS, DOGS]
    assert retriever.queries == ["cats", "dogs"]


async def test_bad_query_is_a_tool_error() -> None:
    retriever = FakeRetriever([CATS])
    io = SearchingIO(RecordingIO(), retriever)

    results = await io.run_tools([search("a", "  "), search("b", 42)])

    assert all(r.is_error for r in results)
    assert retriever.queries == []
    assert io.citations == []


async def test_search_failure_is_a_tool_error() -> None:
    io = SearchingIO(RecordingIO(), FakeRetriever(error=OSError("db down")))

    (result,) = await io.run_tools([search("a", "cats")])

    assert result.is_error
    assert json.loads(result.content) == "documentation search is unavailable"


class FakeStore:
    """Returns its hits in order and records the search arguments."""

    def __init__(self, hits: list[Hit]) -> None:
        self.hits = hits
        self.searches: list[tuple[list[float], int]] = []

    async def search(self, embedding: Sequence[float], limit: int) -> list[Hit]:
        self.searches.append((list(embedding), limit))
        return self.hits[:limit]


async def test_retriever_embeds_the_query_and_returns_chunks() -> None:
    store = FakeStore([Hit(CATS, 0.1), Hit(DOGS, 0.5)])
    retriever = Retriever(FakeEmbedder(), store, limit=1)  # type: ignore[arg-type]

    assert await retriever.search("cat") == [CATS]
    assert store.searches == [([1.0, 0.0, 1.0], 1)]
