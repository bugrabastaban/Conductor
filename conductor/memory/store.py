"""Persist application-owned vectors and scope all retrieval to the requested user."""

from collections.abc import Sequence
from functools import cached_property
from pathlib import Path

from chromadb import Collection, PersistentClient
from chromadb.api.types import Metadata, Where
from chromadb.config import Settings as ChromaSettings

from conductor.schemas import Memory


def records(
    ids: Sequence[str], documents: Sequence[str | None], metadata: Sequence[Metadata | None]
) -> list[Memory]:
    return [
        Memory.model_validate({"id": key, "text": document, **(meta or {})})
        for key, document, meta in zip(ids, documents, metadata, strict=True)
    ]


class MemoryStore:
    def __init__(self, path: Path) -> None:
        self.path = path.absolute()

    @cached_property
    def _collection(self) -> Collection:
        return PersistentClient(
            path=self.path, settings=ChromaSettings(anonymized_telemetry=False)
        ).get_or_create_collection(
            "conductor_memories",
            configuration={"hnsw": {"space": "cosine"}},
            embedding_function=None,
        )

    def put(self, items: Sequence[Memory], vectors: list[list[float]]) -> None:
        if not items:
            return
        embeddings: list[Sequence[float] | Sequence[int]] = [*vectors]
        self._collection.upsert(
            ids=[item.id for item in items],
            documents=[item.text for item in items],
            metadatas=[
                {
                    "user_id": item.user_id,
                    "task_id": item.task_id,
                    "kind": item.kind,
                    "created_at": item.created_at.isoformat(),
                }
                for item in items
            ],
            embeddings=embeddings,
        )

    def has_user(self, user_id: str) -> bool:
        return bool(self._collection.get(where={"user_id": user_id}, include=[], limit=1)["ids"])

    def nearest(
        self, user_id: str, vector: list[float], top_k: int, minimum: float
    ) -> list[Memory]:
        embeddings: list[Sequence[float] | Sequence[int]] = [vector]
        result = self._collection.query(
            query_embeddings=embeddings,
            where={"user_id": user_id},
            n_results=top_k,
            include=["documents", "metadatas", "distances"],
        )
        documents, metadata, distances = (
            result["documents"],
            result["metadatas"],
            result["distances"],
        )
        if documents is None or metadata is None or distances is None:
            raise RuntimeError("Missing memory search fields")
        return [
            item
            for item, distance in zip(
                records(result["ids"][0], documents[0], metadata[0]), distances[0], strict=True
            )
            if 1.0 - distance > minimum
        ]

    def list(self, user_id: str | None = None, q: str | None = None) -> list[Memory]:
        where: Where | None = {"user_id": user_id} if user_id is not None else None
        result = self._collection.get(where=where, include=["documents", "metadatas"])
        documents, metadata = result["documents"], result["metadatas"]
        if documents is None or metadata is None:
            raise RuntimeError("Missing memory list fields")
        items = records(result["ids"], documents, metadata)
        return sorted(
            (item for item in items if q is None or q.casefold() in item.text.casefold()),
            key=lambda item: (item.created_at, item.id),
            reverse=True,
        )

    def delete(self, key: str) -> bool:
        if not self._collection.get(ids=[key], include=[])["ids"]:
            return False
        self._collection.delete(ids=[key])
        return True

    def clear(self, user_id: str | None = None) -> int:
        where: Where | None = {"user_id": user_id} if user_id is not None else None
        ids = self._collection.get(where=where, include=[])["ids"]
        # Bound each request to Chroma's supported batch size, even for a large local store.
        for start in range(0, len(ids), 100):
            self._collection.delete(ids=ids[start : start + 100])
        return len(ids)
