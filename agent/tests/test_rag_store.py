"""Chunk store and ingestion against a real Postgres with pgvector.

Skipped unless DATABASE_URL is set (`docker compose up -d` provides one).
Each test runs in a throwaway database, so real data is never touched.
"""

import os
from collections.abc import AsyncIterator
from pathlib import Path

import psycopg
import pytest
from fakes import FakeEmbedder
from psycopg.conninfo import make_conninfo

from agent.rag.chunking import Chunk
from agent.rag.ingest import ingest, load_chunks, markdown_files
from agent.rag.store import ChunkStore, open_store

TEST_DB = "agent_rag_test"


@pytest.fixture
async def store() -> AsyncIterator[ChunkStore]:
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL not set")
    admin = await psycopg.AsyncConnection.connect(url, autocommit=True)
    await admin.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
    await admin.execute(f"CREATE DATABASE {TEST_DB}")
    store = await open_store(make_conninfo(url, dbname=TEST_DB))
    yield store
    await store.close()
    await admin.execute(f"DROP DATABASE {TEST_DB}")
    await admin.close()


CAT = Chunk("pets.md", "Cats", "The cat sleeps. A cat purrs.")
DOG = Chunk("pets.md", "Dogs", "The dog barks.")


async def test_search_returns_closest_first(store: ChunkStore) -> None:
    embedder = FakeEmbedder()
    await ingest(store, embedder, [CAT, DOG])

    hits = await store.search(embedder.embed_query("where is my dog"), limit=2)

    assert [h.chunk for h in hits] == [DOG, CAT]
    assert hits[0].distance < hits[1].distance


async def test_ingest_replaces_the_corpus(store: ChunkStore) -> None:
    embedder = FakeEmbedder()
    await ingest(store, embedder, [CAT, DOG])
    await ingest(store, embedder, [DOG])

    hits = await store.search(embedder.embed_query("cat"), limit=5)

    assert [h.chunk for h in hits] == [DOG]


def test_load_chunks_from_files_and_directories(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "b.md").write_text("# B\n\nBee.")
    (tmp_path / "docs" / "skip.txt").write_text("not markdown")
    (tmp_path / "a.md").write_text("# A\n\nAy.")

    files = markdown_files([tmp_path / "a.md", tmp_path / "docs"])
    chunks = load_chunks(files)

    assert [(c.heading, c.text) for c in chunks] == [("A", "# A\n\nAy."), ("B", "# B\n\nBee.")]
