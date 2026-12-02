# The agent service; the same image runs the docs ingestion.
FROM python:3.14-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy

WORKDIR /app
# Dependencies first, so code changes do not reinstall them.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

# Bake the embedding model into the image: containers start offline.
ENV PATH=/app/.venv/bin:$PATH \
    FASTEMBED_CACHE_PATH=/opt/fastembed
RUN python -c "from agent.rag.embedding import FastEmbedder; FastEmbedder()" \
    && useradd --system --create-home app \
    && chown -R app /opt/fastembed
ENV HF_HUB_OFFLINE=1

USER app
ENV AGENT_ADDRESS=0.0.0.0:50051
EXPOSE 50051
CMD ["python", "-m", "agent"]
