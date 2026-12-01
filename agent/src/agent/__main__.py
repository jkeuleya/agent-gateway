"""Run the agent's gRPC server backed by Claude: `uv run python -m agent`.

Configuration (environment variables):
  AGENT_ADDRESS  address to listen on (default 127.0.0.1:50051)
  CLAUDE_MODEL   Claude model id (default claude-opus-5-5)
  DATABASE_URL   Postgres with the indexed docs (default: the compose service)
Credentials are resolved by the Anthropic SDK: ANTHROPIC_API_KEY, or a
profile created with `ant auth login`.
"""

import asyncio
import logging
import os

import anthropic

from agent.claude import DEFAULT_MODEL, ClaudeLLM
from agent.logs import setup_logging
from agent.rag.embedding import FastEmbedder
from agent.rag.search import Retriever
from agent.rag.store import DEFAULT_DATABASE_URL, open_store
from agent.server import create_server

log = logging.getLogger("agent")


async def serve(address: str, model: str, database_url: str) -> None:
    store = await open_store(database_url)
    try:
        retriever = Retriever(FastEmbedder(), store)
        llm = ClaudeLLM(anthropic.AsyncAnthropic(), model)
        server, _ = create_server(llm, address, retriever)
        await server.start()
        log.info("agent listening on %s with model %s", address, model)
        await server.wait_for_termination()
    finally:
        await store.close()


def main() -> None:
    setup_logging()
    asyncio.run(
        serve(
            os.environ.get("AGENT_ADDRESS", "127.0.0.1:50051"),
            os.environ.get("CLAUDE_MODEL", DEFAULT_MODEL),
            os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL),
        )
    )


if __name__ == "__main__":
    main()
