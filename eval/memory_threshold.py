"""Score the frozen dev seed against unique dev goals using installed embeddings."""

import json
import math
from pathlib import Path
from typing import Any

from conductor.config.settings import Settings
from conductor.memory.embedding import EmbeddingProvider
from conductor.schemas import GoldenTask
from eval.data import ROOT, records
from eval.run_tasks import offline_embedding


def diagnostic(
    embeddings: EmbeddingProvider, minimum: float, root: Path = ROOT
) -> list[dict[str, Any]]:
    tasks = records(root / "datasets/tasks/dev.jsonl", GoldenTask)
    source = next(t for t in tasks if t.category == "memory_pair")
    goals = {t.goal: t for t in tasks}
    rows = []
    for seed in source.memory_seed:
        vector, *targets = embeddings.embed([seed.text, *goals])
        for task, target in zip(goals.values(), targets, strict=True):
            score = sum(a * b for a, b in zip(vector, target, strict=True)) / (
                math.hypot(*vector) * math.hypot(*target)
            )
            rows.append(
                {
                    "id": task.id,
                    "paired_goal": task.goal == source.goal,
                    "cosine": score,
                    "above_current": score > minimum,
                }
            )
    return rows


if __name__ == "__main__":
    settings = Settings(eval_mode="replay")
    print(
        json.dumps(diagnostic(offline_embedding(settings), settings.memory_min_relevance), indent=2)
    )
