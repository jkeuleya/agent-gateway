"""Run the agent's gRPC server backed by Claude: `uv run python -m agent`.

Configuration (environment variables):
  AGENT_ADDRESS  address to listen on (default 127.0.0.1:50051)
  CLAUDE_MODEL   Claude model id (default claude-opus-5-5)
Credentials are resolved by the Anthropic SDK: ANTHROPIC_API_KEY, or a
profile created with `ant auth login`.
"""

import asyncio
import logging
import os

import anthropic

from agent.claude import DEFAULT_MODEL, ClaudeLLM
from agent.server import create_server

log = logging.getLogger("agent")


async def serve(address: str, model: str) -> None:
    server, _ = create_server(ClaudeLLM(anthropic.AsyncAnthropic(), model), address)
    await server.start()
    log.info("agent listening on %s with model %s", address, model)
    await server.wait_for_termination()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    asyncio.run(
        serve(
            os.environ.get("AGENT_ADDRESS", "127.0.0.1:50051"),
            os.environ.get("CLAUDE_MODEL", DEFAULT_MODEL),
        )
    )


if __name__ == "__main__":
    main()
