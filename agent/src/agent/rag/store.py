"""Chunk store in Postgres: one row per chunk, searched with pgvector."""

from collections.abc import Sequence
from dataclasses import dataclass

import psycopg
from pgvector.psycopg import register_vector_async

from agent.rag.chunking import Chunk

DEFAULT_DATABASE_URL = "postgresql://agent:agent@127.0.0.1:55432/agent"


@dataclass(frozen=True)
class Hit:
    """A chunk found by a search, with its cosine distance (0 = same meaning)."""

    chunk: Chunk
    distance: float


class ChunkStore:
    def __init__(self, conn: psycopg.AsyncConnection) -> None:
        self._conn = conn

    async def create_schema(self, dimension: int) -> None:
        """Create the table if missing. `dimension` must match the embedder."""
        await self._conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS chunks (
                id bigserial PRIMARY KEY,
                source text NOT NULL,
                heading text NOT NULL,
                content text NOT NULL,
                embedding vector({int(dimension)}) NOT NULL
            )
            """
        )
        # HNSW: an approximate index that keeps searches fast as the corpus grows.
        await self._conn.execute(
            "CREATE INDEX IF NOT EXISTS chunks_embedding_idx"
            " ON chunks USING hnsw (embedding vector_cosine_ops)"
        )

    async def replace_all(
        self, chunks: Sequence[Chunk], embeddings: Sequence[Sequence[float]]
    ) -> None:
        """Swap the whole corpus atomically: searches never see a half-loaded one."""
        async with self._conn.transaction(), self._conn.cursor() as cur:
            await cur.execute("DELETE FROM chunks")
            await cur.executemany(
                "INSERT INTO chunks (source, heading, content, embedding)"
                " VALUES (%s, %s, %s, %s::vector)",
                [
                    (c.source, c.heading, c.text, list(e))
                    for c, e in zip(chunks, embeddings, strict=True)
                ],
            )

    async def search(self, embedding: Sequence[float], limit: int) -> list[Hit]:
        """The `limit` chunks closest to `embedding`, closest first."""
        cur = await self._conn.execute(
            "SELECT source, heading, content, embedding <=> %s::vector AS distance"
            " FROM chunks ORDER BY distance LIMIT %s",
            (list(embedding), limit),
        )
        return [
            Hit(Chunk(source, heading, content), distance)
            for source, heading, content, distance in await cur.fetchall()
        ]

    async def close(self) -> None:
        await self._conn.close()


async def open_store(url: str) -> ChunkStore:
    """Connect, enable pgvector and teach psycopg the `vector` type."""
    conn = await psycopg.AsyncConnection.connect(url, autocommit=True)
    await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
    await register_vector_async(conn)
    return ChunkStore(conn)
