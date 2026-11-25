import asyncio
import json
from email.utils import formatdate

import httpx
import pytest
from pydantic import BaseModel

from conductor.llm.base import (
    FakeLLM,
    LLMRequest,
    LLMResponse,
    Message,
    ProviderError,
    StructuredOutputError,
    ToolDefinition,
)
from conductor.llm.gemini import GeminiProvider
from conductor.llm.groq import GroqProvider
from conductor.llm.live import LiveCalls, ReplayMiss, RetryExhausted, cache_key


class Answer(BaseModel):
    answer: str


class Count(BaseModel):
    count: int


class Clock:
    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    async def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds

    def layer(self, path, **kwargs):
        return LiveCalls(
            path,
            kwargs.pop("rpm", {"p": 10}),
            monotonic=lambda: self.now,
            wall_time=lambda: 0,
            sleep=self.sleep,
            jitter=lambda: 0.25,
            **kwargs,
        )


def req(**updates):
    return LLMRequest(model="model", messages=[Message(role="user", content="Q")], **updates)


def test_canonical_key():
    first = ToolDefinition(name="a", description="", parameters={"a": 1, "b": 2})
    same = first.model_copy(update={"parameters": {"b": 2, "a": 1}})
    second = first.model_copy(update={"name": "b"})
    original = req(tools=[first, second], response_schema=Answer)
    key = cache_key("p", original)
    assert len(key) == 64
    assert key == cache_key("p", req(tools=[same, second], response_schema=Answer))
    for field, value in [
        ("model", "other"),
        ("temperature", 1.0),
        ("run_index", 1),
        ("tools", [second, first]),
        ("response_schema", Count),
        ("response_schema", None),
        ("messages", [Message(role="user", content="q")]),
    ]:
        assert key != cache_key("p", original.model_copy(update={field: value}))
    assert key != cache_key("other", original)
    messages = [Message(role="user", content=word) for word in ("first", "second")]
    assert cache_key("p", original.model_copy(update={"messages": messages})) != cache_key(
        "p", original.model_copy(update={"messages": messages[::-1]})
    )


def test_fake_validates_and_records_in_order():
    request = req(response_schema=Answer)
    fake = FakeLLM([LLMResponse(text='{"count":1}'), LLMResponse(text='{"answer":"ok"}')])
    with pytest.raises(ValueError):
        asyncio.run(fake.generate(request))
    assert asyncio.run(fake.generate(request)).text == '{"answer":"ok"}'
    with pytest.raises(AssertionError, match="exhausted"):
        asyncio.run(fake.generate(request))
    assert fake.requests == [request] * 3


def test_replay_and_live_hits_keep_timing_and_skip_factory(tmp_path):
    clock = Clock()
    live = clock.layer(tmp_path)
    replay = clock.layer(tmp_path, mode="replay")
    request = req(response_schema=Answer)

    class TimedFake(FakeLLM):
        async def generate(self, request):
            clock.now += 0.375
            return await super().generate(request)

    def forbidden():
        pytest.fail("Replay/cache hit requested credentials")

    with pytest.raises(ReplayMiss):
        asyncio.run(replay.generate("p", request, forbidden))
    fake = TimedFake([LLMResponse(text='{"answer":"ok"}', tokens_in=12, tokens_out=3)])
    first = asyncio.run(live.generate("p", request, lambda: fake))
    assert first.latency_ms == 375 and not first.cached
    for layer in live, replay:
        hit = asyncio.run(layer.generate("p", request, forbidden))
        assert hit == first.model_copy(update={"cached": True})
    assert len(list(tmp_path.iterdir())) == 1


def test_invalid_output_never_cached(tmp_path):
    class UncheckedProvider:
        async def generate(self, request):
            return LLMResponse(text='{"private":"user@example.test"}')

    fake = UncheckedProvider()
    with pytest.raises(ValueError):
        asyncio.run(
            Clock().layer(tmp_path).generate("p", req(response_schema=Answer), lambda: fake)
        )
    assert not list(tmp_path.iterdir())


def test_retry_and_rolling_limit_every_attempt(tmp_path):
    clock = Clock()
    layer = clock.layer(tmp_path, rpm={"p": 2, "other": 1})
    fake = FakeLLM(
        [
            ProviderError(500),
            ProviderError(429, "3"),
            LLMResponse(text="ok"),
            LLMResponse(text="other"),
        ]
    )
    asyncio.run(layer.generate("p", req(), lambda: fake))
    asyncio.run(layer.generate("other", req(), lambda: fake))
    assert clock.sleeps == [1.25, 3, 55.75]
    assert len(fake.requests) == 4


@pytest.mark.parametrize(
    "errors, limits, expected, sleeps",
    [
        ([ProviderError(401)], {}, ProviderError, []),
        ([OSError()], {}, OSError, []),
        ([ProviderError(503)] * 3, {"max_attempts": 3}, RetryExhausted, [1.25, 2.25]),
        ([ProviderError(429, "61")], {"max_wait": 60}, RetryExhausted, []),
        ([ProviderError(502)], {"max_wait": 59, "rpm": {"p": 1}}, RetryExhausted, [1.25]),
    ],
)
def test_failure_limits(tmp_path, errors, limits, expected, sleeps):
    clock = Clock()
    fake = FakeLLM(errors)
    with pytest.raises(expected) as caught:
        asyncio.run(clock.layer(tmp_path, **limits).generate("p", req(), lambda: fake))
    assert clock.sleeps == sleeps and not list(tmp_path.iterdir())
    if expected is RetryExhausted:
        reason = "attempt_limit" if "max_attempts" in limits else "wait_budget"
        assert caught.value.args == (reason, len(fake.requests), errors[-1].status)


def test_rate_wait_before_first_attempt_has_no_http_status(tmp_path):
    layer = Clock().layer(tmp_path, rpm={"p": 1}, max_wait=0)
    fake = FakeLLM([LLMResponse(text="ok")])
    asyncio.run(layer.generate("p", req(), lambda: fake))
    with pytest.raises(RetryExhausted) as caught:
        asyncio.run(layer.generate("p", req(run_index=1), lambda: fake))
    assert caught.value.args == ("wait_budget", 0, None)
    assert len(fake.requests) == 1


def test_http_date_and_missing_usage(tmp_path):
    clock = Clock()
    fake = FakeLLM([ProviderError(503, formatdate(9, usegmt=True)), LLMResponse(text="ok")])
    response = asyncio.run(clock.layer(tmp_path).generate("p", req(), lambda: fake))
    assert clock.sleeps == [9] and response.tokens_in is response.tokens_out is None


@pytest.mark.parametrize("provider", ["gemini", "groq"])
@pytest.mark.parametrize("scenario", ["success", "quota", "invalid", "partial"])
def test_adapter_uses_native_schema_and_single_transport_attempt(provider, scenario):
    bodies = []
    content = '{"answer":"ok"}' if scenario != "invalid" else "{}"

    def handle(request):
        body = json.loads(request.content)
        bodies.append(body)
        if scenario == "quota":
            return httpx.Response(
                429, headers={"Retry-After": "7"}, json={"error": {"message": "quota"}}
            )
        if provider == "gemini":
            assert body["generationConfig"]["responseJsonSchema"]["properties"]["answer"]
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {"parts": [{"text": content}], "role": "model"},
                            "finishReason": "MAX_TOKENS" if scenario == "partial" else "STOP",
                        }
                    ],
                    "usageMetadata": {
                        "promptTokenCount": 2,
                        "candidatesTokenCount": 3,
                        "totalTokenCount": 5,
                    },
                },
            )
        fmt = body["response_format"]["json_schema"]
        assert fmt["strict"] and fmt["schema"]["additionalProperties"] is False
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "length" if scenario == "partial" else "stop",
                        "message": {"content": content},
                    }
                ],
                "usage": {"prompt_tokens": 2, "completion_tokens": 3},
            },
        )

    adapter_cls = GeminiProvider if provider == "gemini" else GroqProvider
    adapter = adapter_cls("offline-placeholder", httpx.MockTransport(handle))
    call = adapter.generate(req(response_schema=Answer))
    if scenario == "quota":
        with pytest.raises(ProviderError) as error:
            asyncio.run(call)
        assert error.value.status == 429 and error.value.retry_after == "7"
    elif scenario != "success":
        with pytest.raises(StructuredOutputError) as error:
            asyncio.run(call)
        assert error.value.issues[0].code == (
            "missing" if scenario == "invalid" else "incomplete_response"
        )
    else:
        result = asyncio.run(call)
        assert (result.text, result.tokens_in, result.tokens_out) == (content, 2, 3)
    assert len(bodies) == 1


def test_generic_call_reused_across_simultaneous_requests(tmp_path):
    from conductor.llm.base import CallResult

    class SearchResult(CallResult):
        titles: list[str]

    clock = Clock()
    layer = clock.layer(tmp_path, rpm={"search": 1})
    starts = []
    first_started = asyncio.Event()
    second_started = asyncio.Event()

    async def lookup(index):
        starts.append(clock.now)
        if index == 0:
            first_started.set()
            await second_started.wait()
        else:
            second_started.set()
        return SearchResult(titles=[str(index)])

    async def both():
        first = asyncio.create_task(
            layer.call("search", {"query": 0}, lambda: lookup(0), SearchResult)
        )
        await first_started.wait()
        second = await layer.call("search", {"query": 1}, lambda: lookup(1), SearchResult)
        return (await first).titles, second.titles

    assert asyncio.run(both()) == (["0"], ["1"])
    assert clock.sleeps == [60] and starts == [0, 60]


def test_atomic_write_failure_leaves_no_entry(tmp_path, monkeypatch):
    import conductor.llm.live as live

    def fail_replace(source, dest):
        assert source.parent == dest.parent
        assert json.loads(source.read_text())["text"] == "ok"
        raise OSError("cache unavailable")

    monkeypatch.setattr(live.os, "replace", fail_replace)
    fake = FakeLLM([LLMResponse(text="ok")])
    with pytest.raises(OSError, match="cache unavailable"):
        asyncio.run(Clock().layer(tmp_path).generate("p", req(), lambda: fake))
    assert not list(tmp_path.iterdir())
