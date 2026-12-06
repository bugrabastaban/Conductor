"""Credential-free ASGI entry point for the isolated Compose showcase."""

import json
from pathlib import Path

from pydantic import JsonValue

from conductor.api.main import create_app
from conductor.config.settings import Settings
from conductor.demo import GOAL
from conductor.llm.base import FakeLLM, LLMRequest, LLMResponse
from conductor.schemas import Plan, ReviewCriteria

# Image-owned, read-only seed. Reopening this app inserts no tasks or approvals.
_seed = json.loads(Path(__file__).with_name("showcase_seed.json").read_bytes())
_plan = Plan.model_validate(_seed["plan"])
if _plan.goal != GOAL:
    raise ValueError("Showcase seed and launcher goals differ")


class ShowcaseModel:
    async def generate(self, request: LLMRequest) -> LLMResponse:
        context = request.messages[1].content
        answer: JsonValue
        if request.response_schema is Plan:
            if context != "Goal (JSON data)\n" + json.dumps(GOAL):
                raise ValueError("This isolated backend supports only the packaged showcase goal")
            answer = _plan.model_dump(mode="json")
        elif request.response_schema is ReviewCriteria:
            answer = {
                name: {
                    "verdict": "pass",
                    "reason": "Scripted assessment of the showcase candidate.",
                }
                for name in ReviewCriteria.model_fields
            }
        else:
            job = json.loads(context.split("\n", 1)[1])
            if job["goal"] != GOAL:
                raise ValueError("Unexpected showcase assignment")
            step = job["subtask"]["id"]
            turn = sum(message.role == "assistant" for message in request.messages)
            answer = _seed["turns"][step][turn]
            if step == "s4" and turn:
                observation = json.loads(request.messages[-1].content.split("\n", 1)[1])
                if json.loads(observation).get("simulated") is not True:
                    raise ValueError("Missing simulated delivery receipt")
        response = LLMResponse(text=json.dumps(answer), tokens_in=0, tokens_out=0)
        return await FakeLLM([response]).generate(request)


app = create_app(
    settings=Settings(
        _env_file=None,  # type: ignore[call-arg]  # BaseSettings constructor-only override.
        # Use normal cache and executor semantics with an exclusively local model factory.
        eval_mode="live",
        tools_mode="fixture",
        llm_provider="gemini",
        gemini_model="scripted-showcase-v1",
        gemini_api_key=None,
        groq_api_key=None,
        tavily_api_key=None,
        gemini_rpm=1000,
    ),
    factory=ShowcaseModel,
    memory_enabled=False,
)
