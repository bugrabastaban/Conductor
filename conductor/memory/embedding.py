"""Local embeddings behind the same interface used by deterministic tests."""

from collections.abc import Sequence
from functools import cached_property
from threading import Lock
from typing import Protocol

from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

MODEL = "all-MiniLM-L6-v2"


class EmbeddingProvider(Protocol):
    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


class MiniLM:
    def __init__(self, model: str = MODEL) -> None:
        if model != ONNXMiniLM_L6_V2.MODEL_NAME:
            raise ValueError("EMBEDDING_MODEL must be all-MiniLM-L6-v2")
        self._lock = Lock()

    @cached_property
    def _encoder(self) -> ONNXMiniLM_L6_V2:
        return ONNXMiniLM_L6_V2(preferred_providers=["CPUExecutionProvider"])

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        with self._lock:
            return [vector.tolist() for vector in self._encoder(list(texts))]


class FakeEmbedding:
    """Use explicit vectors so tests can set exact similarity and order."""

    def __init__(self, vectors: dict[str, list[float]]) -> None:
        self.vectors = vectors

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [self.vectors[text][:] for text in texts]
