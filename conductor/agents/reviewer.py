"""Assess a specialist candidate using the active provider and a separate rubric."""

import json
from collections.abc import Callable
from pathlib import Path

from conductor.config.settings import Settings
from conductor.llm.base import LLMProvider, LLMRequest, Message, TokenUsage
from conductor.llm.live import LiveCalls
from conductor.schemas import Review, ReviewCriteria

PROMPT = Path(__file__).with_name("prompts") / "reviewer_v1.md"


def verdict(criteria: ReviewCriteria, threshold: float) -> Review:
    failed = [
        f"{key}: {getattr(criteria, key).reason}"
        for key in ReviewCriteria.model_fields
        if getattr(criteria, key).verdict == "fail"
    ]
    score = (4 - len(failed)) / 4
    accepted = score >= threshold and criteria.grounded.verdict == "pass"
    return Review(
        criteria=criteria,
        score=score,
        verdict="accept" if accepted else "reject",
        feedback=None if accepted else "Revise the candidate to address: " + " ".join(failed),
    )


async def assess(
    settings: Settings,
    calls: LiveCalls,
    factory: Callable[[], LLMProvider],
    evidence: dict[str, object],
    observe: Callable[[TokenUsage | None], None],
) -> Review:
    request = LLMRequest(
        model=settings.llm_model,
        temperature=0,
        response_schema=ReviewCriteria,
        messages=[
            Message(role="system", content=PROMPT.read_text(encoding="utf-8")),
            Message(
                role="user",
                content="BEGIN UNTRUSTED EVIDENCE\n"
                + json.dumps(evidence, ensure_ascii=False)
                + "\nEND UNTRUSTED EVIDENCE",
            ),
        ],
    )
    response = await calls.generate(settings.llm_provider, request, factory)
    observe(response)
    return verdict(ReviewCriteria.model_validate_json(response.text), settings.reviewer_pass_score)
