import json
import re
from collections.abc import Callable
from typing import Literal

from pydantic import field_validator

from conductor.config.providers import make_llm_provider
from conductor.config.settings import Settings
from conductor.llm.base import LLMProvider, LLMRequest, Message
from conductor.llm.live import LiveCalls
from conductor.schemas import NonEmptyText, Schema
from eval.common import judge_config
from eval.data import ROOT


class Judgment(Schema):
    verdict: Literal["pass", "fail"]
    reason: NonEmptyText

    @field_validator("reason")
    @classmethod
    def one_sentence(cls, value: str) -> str:
        if "\n" in value or re.search(r"[.!?]\s+[A-Z]", value):
            raise ValueError("Give one concise sentence")
        return value


def judgment_request(model: str, payload: object) -> LLMRequest:
    return LLMRequest(
        model=model,
        temperature=0,
        response_schema=Judgment,
        messages=[
            Message(
                role="system", content="Judge v1\n" + (ROOT / "eval/judge_v1.md").read_text("utf-8")
            ),
            Message(role="user", content=json.dumps(payload, ensure_ascii=False)),
        ],
    )


async def judge(
    cfg: Settings,
    calls: LiveCalls,
    criterion: str,
    deliverable: str,
    evidence: object,
    factory: Callable[[], LLMProvider] | None = None,
) -> Judgment:
    config = judge_config(cfg)
    request = judgment_request(
        config.llm_model, {"criterion": criterion, "deliverable": deliverable, "evidence": evidence}
    )
    response = await calls.generate(
        config.llm_provider, request, factory or (lambda: make_llm_provider(config))
    )
    return Judgment.model_validate_json(response.text)
