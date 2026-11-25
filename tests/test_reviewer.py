import asyncio
import itertools
import json

import pytest

from conductor.agents.reviewer import assess, verdict
from conductor.config.defaults import REVIEWER_PASS_SCORE
from conductor.config.settings import Settings
from conductor.llm.base import FakeLLM, LLMResponse
from conductor.llm.live import LiveCalls, cache_key
from conductor.schemas import ReviewCriteria


def assessment(*failed):
    return {
        key: {
            "verdict": "fail" if key in failed else "pass",
            "reason": f"Check {key} against the evidence.",
        }
        for key in ReviewCriteria.model_fields
    }


@pytest.mark.parametrize("bits", list(itertools.product([False, True], repeat=4)))
def test_rubric(bits):
    failed = [key for key, flag in zip(ReviewCriteria.model_fields, bits, strict=True) if flag]
    review = verdict(ReviewCriteria.model_validate(assessment(*failed)), REVIEWER_PASS_SCORE)
    assert review.score == (4 - len(failed)) / 4
    assert (review.verdict == "accept") == (
        "grounded" not in failed and "complete" not in failed and len(failed) <= 1
    )
    if review.verdict == "reject":
        assert all(key in review.feedback for key in failed)


def test_grounded_but_incomplete_is_rejected_at_threshold():
    criteria = ReviewCriteria.model_validate(assessment("complete"))
    review = verdict(criteria, REVIEWER_PASS_SCORE)
    assert review.score == 0.75
    assert review.criteria.grounded.verdict == "pass"
    assert review.verdict == "reject"
    assert "complete" in review.feedback


def test_reviewer_still_uses_configured_threshold():
    criteria = ReviewCriteria.model_validate(assessment("format"))
    assert verdict(criteria, 0.75).verdict == "accept"
    assert verdict(criteria, 1).verdict == "reject"


def test_reviewer_cache_identity_and_parameters(tmp_path):
    from conductor.agents.specialists import Decision

    fake = FakeLLM([LLMResponse(text=json.dumps(assessment()))])
    config = Settings(_env_file=None)
    result = asyncio.run(
        assess(
            config,
            LiveCalls(tmp_path, {config.llm_provider: 100}),
            lambda: fake,
            {"candidate": "evidence"},
            lambda _: None,
        )
    )
    assert result.verdict == "accept"
    r = fake.requests[0]
    assert r.temperature == 0 and not r.tools and r.response_schema is ReviewCriteria
    for changes in (
        {"response_schema": Decision},
        {"temperature": 0.4},
        {"messages": r.messages[1:]},
    ):
        assert cache_key("provider", r) != cache_key("provider", r.model_copy(update=changes))
