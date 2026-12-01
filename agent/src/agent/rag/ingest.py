"""Load Markdown docs into the chunk store.

Run from the repository root, so sources are recorded as repo paths:

    uv run --project agent python -m agent.rag.ingest README.md docs

Every run replaces the whole corpus. DATABASE_URL selects the database
(default: the compose service on 127.0.0.1:55432).
"""

import asyncio
import logging
import os
import sys
from collections.abc import Iterable
from pathlib import Path

from agent.logs import setup_logging
from agent.rag.chunking import Chunk, split_markdown
from agent.rag.embedding import Embedder, FastEmbedder
from agent.rag.store import DEFAULT_DATABASE_URL, ChunkStore, open_store

# Named explicitly: as `python -m`, __name__ would be "__main__".
log = logging.getLogger("agent.rag.ingest")


def markdown_files(paths: Iterable[Path]) -> list[Path]:
    """The given files, plus every `.md` file under the given directories."""
    files: list[Path] = []
    for path in paths:
        files.extend(sorted(path.rglob("*.md")) if path.is_dir() else [path])
    return files


def load_chunks(files: Iterable[Path]) -> list[Chunk]:
    return [
        chunk
        for file in files
        for chunk in split_markdown(file.as_posix(), file.read_text(encoding="utf-8"))
    ]


async def ingest(store: ChunkStore, embedder: Embedder, chunks: list[Chunk]) -> None:
    await store.create_schema(embedder.dimension)
    embeddings = embedder.embed_passages([c.text for c in chunks])
    await store.replace_all(chunks, embeddings)


async def main(args: list[str]) -> None:
    if not args:
        sys.exit("usage: python -m agent.rag.ingest PATH...")
    files = markdown_files(Path(a) for a in args)
    chunks = load_chunks(files)
    log.info("split %d file(s) into %d chunk(s)", len(files), len(chunks))
    store = await open_store(os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL))
    try:
        await ingest(store, FastEmbedder(), chunks)
    finally:
        await store.close()
    log.info("stored %d chunk(s)", len(chunks))


if __name__ == "__main__":
    setup_logging()
    asyncio.run(main(sys.argv[1:]))
