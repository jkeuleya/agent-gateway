"""Turn text into vectors whose distance reflects how close meanings are."""

from collections.abc import Sequence
from typing import Protocol

DEFAULT_MODEL = "BAAI/bge-small-en-v1.5"


class Embedder(Protocol):
    """An embedding model. Passages and queries may be encoded differently."""

    @property
    def dimension(self) -> int:
        """Length of every vector this model produces."""
        ...

    def embed_passages(self, texts: Sequence[str]) -> list[list[float]]:
        """Vectors for documents to search in."""
        ...

    def embed_query(self, text: str) -> list[float]:
        """Vector for a question to search with."""
        ...


class FastEmbedder:
    """Local model run with fastembed (ONNX): no API key, no network after download."""

    def __init__(self, model_name: str = DEFAULT_MODEL) -> None:
        # Imported here: loading fastembed is slow and tests never need it.
        from fastembed import TextEmbedding

        self._model = TextEmbedding(model_name)

    @property
    def dimension(self) -> int:
        return self._model.embedding_size

    def embed_passages(self, texts: Sequence[str]) -> list[list[float]]:
        return [v.tolist() for v in self._model.passage_embed(list(texts))]

    def embed_query(self, text: str) -> list[float]:
        return next(iter(self._model.query_embed(text))).tolist()
