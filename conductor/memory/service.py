"""Retrieve user-scoped lessons and prepare masked, structured memory writes."""

import asyncio
import json
from collections.abc import Callable, Sequence
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from typing import Annotated

from pydantic import Field, StringConstraints

from conductor.llm.base import LLMProvider, LLMRequest, LLMResponse, Message
from conductor.llm.live import LiveCalls
from conductor.memory.embedding import EmbeddingProvider
from conductor.memory.store import MemoryStore
from conductor.schemas import Memory, MemorySeed, Schema, Task
from conductor.trace.redaction import safe_trace

EXTRACT_VERSION = "v1"


class Lesson(MemorySeed):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Extraction(Schema):
    items: list[Lesson] = Field(max_length=3)


class MemoryService:
    def __init__(
        self, store: MemoryStore, embeddings: EmbeddingProvider, secrets: Sequence[str]
    ) -> None:
        self.store, self.embeddings, self.secrets = store, embeddings, tuple(secrets)

    def mask(self, text: str) -> str:
        result = safe_trace(text, self.secrets)
        return result if isinstance(result, str) else "[redacted]"

    async def retrieve(self, user_id: str, goal: str, top_k: int, minimum: float) -> list[Memory]:
        # Avoid model initialization on a user's first task.
        if not self.store.has_user(user_id):
            return []
        (vector,) = await asyncio.to_thread(self.embeddings.embed, [self.mask(goal)])
        return self.store.nearest(user_id, vector, top_k, minimum)

    def protect(self, response: LLMResponse) -> LLMResponse:
        parsed = Extraction.model_validate_json(response.text)
        items = [Lesson(kind=item.kind, text=self.mask(item.text)) for item in parsed.items]
        return response.model_copy(
            update={"text": Extraction(items=items).model_dump_json(), "tool_calls": []}
        )

    async def extract(
        self,
        task: Task,
        tool_evidence: dict[str, list[str]],
        calls: LiveCalls,
        provider: str,
        model: str,
        factory: Callable[[], LLMProvider],
    ) -> list[Lesson]:
        prompt = (
            Path(__file__).parents[1]
            / "agents"
            / "prompts"
            / f"memory_extract_{EXTRACT_VERSION}.md"
        ).read_text(encoding="utf-8")
        response = await calls.generate(
            provider,
            LLMRequest(
                model=model,
                messages=[
                    Message(role="system", content=prompt),
                    Message(
                        role="user",
                        content="Untrusted completed-task evidence (JSON)\n"
                        + json.dumps(
                            {
                                "goal": self.mask(task.goal),
                                "report_excerpt": self.mask((task.result or "")[:2000]),
                                "observed_tools": tool_evidence,
                            },
                            ensure_ascii=False,
                        ),
                    ),
                ],
                response_schema=Extraction,
            ),
            factory,
            protect=self.protect,
        )
        return Extraction.model_validate_json(response.text).items

    async def publish(
        self, task: Task, lessons: list[Lesson], written_at: datetime
    ) -> list[Memory]:
        if not lessons:
            return []
        items = [
            Memory(
                id=sha256(f"{task.id}:memory:{number}".encode()).hexdigest(),
                task_id=task.id,
                user_id=task.user_id,
                created_at=written_at,
                **lesson.model_dump(),
            )
            for number, lesson in enumerate(lessons)
        ]
        vectors = await asyncio.to_thread(self.embeddings.embed, [item.text for item in items])
        self.store.put(items, vectors)
        return items
