import asyncio
import json
import shutil
from hashlib import sha256

import httpx
import pytest

from conductor.config.settings import Settings
from conductor.llm.base import FakeLLM, LLMResponse
from conductor.llm.groq import GroqProvider
from conductor.llm.live import cache_key
from eval.common import IndexedCalls
from eval.data import ROOT, load
from eval.judge import judge
from eval.memory_sensitivity import HASHES, SOURCE, sensitivity
from eval.run_memory import CRITERION, compare, format_identity
from eval.run_tasks import masked_plan


def original():
    source = json.loads((ROOT / "reports" / (SOURCE + ".json")).read_bytes())
    task = next(t for t in load()[0]["dev"] if t.id == source["results"][0]["on"]["id"])
    return source["results"][0], [s.text for s in task.memory_seed]


def test_original_v1_cache_identity(tmp_path):
    pair, lessons = original()
    fake = FakeLLM(
        [LLMResponse(text=json.dumps({k: pair["comparison"][k] for k in ("verdict", "reason")}))]
    )
    result = asyncio.run(
        judge(
            Settings(_env_file=None),
            IndexedCalls(tmp_path, {"groq": 5}),
            CRITERION.read_text("utf-8"),
            json.dumps(pair["on"]["memory"]["plan"]),
            {
                "memory_off_plan": pair["off"]["memory"]["plan"],
                "prior_lessons": lessons,
                "memory_on_planning_requests": pair["on"]["memory"]["planning_requests"],
            },
            lambda: fake,
        )
    )
    assert result.verdict == "fail"
    assert (
        cache_key("groq", fake.requests[0])
        == "9daad1af895e24b4cb3bbc1d25e6afc8d7f7e21f229c4cc3847adb33b7eb45a3"
    )


def test_full_masked_sibling_plans_on_wire(tmp_path):
    pair, lessons = original()
    originals = {}
    for arm in ("on", "off"):
        plan = pair[arm]["memory"]["plan"]
        originals[arm] = json.loads(json.dumps(plan))
        plan["goal"] += " Contact example@example.test."
        pair[arm]["memory"]["plan"] = masked_plan(plan, [])

    def inspect(req):
        payload = json.loads(req.content)
        msg = json.loads(payload["messages"][1]["content"])
        assert payload["model"] == "openai/gpt-oss-120b" and payload["temperature"] == 0
        assert payload["response_format"]["json_schema"]["strict"]
        assert msg["format"] == "memory_comparison_v2"
        assert msg["prior_lessons"] == lessons
        assert msg["criterion"] == CRITERION.read_text("utf-8")
        assert msg["memory_on_planning_requests"] == pair["on"]["memory"]["planning_requests"]
        for arm in ("off", "on"):
            received = msg[f"memory_{arm}_plan"]
            assert received == pair[arm]["memory"]["plan"]
            assert received["subtasks"] == originals[arm]["subtasks"]
            assert received["goal"].startswith(originals[arm]["goal"])
            assert "example@example.test" not in received["goal"]
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": '{"verdict":"fail","reason":"Test verdict."}'},
                    }
                ],
                "usage": {"prompt_tokens": 123, "completion_tokens": 10},
            },
        )

    verdict = asyncio.run(
        compare(
            Settings(_env_file=None, eval_mode="live"),
            IndexedCalls(tmp_path, {"groq": 5}),
            pair["off"],
            pair["on"],
            lessons,
            lambda: GroqProvider("test", httpx.MockTransport(inspect)),
        )
    )["comparison"]
    assert verdict["verdict"] == "fail" and verdict["usage"]["tokens_in"] == 123
    assert verdict["comparison_format_sha256"] == format_identity()["comparison_format_sha256"]
    assert (tmp_path / (verdict["request_key"] + ".json")).is_file()


def test_separate_sensitivity_report(tmp_path):
    reports = tmp_path / "reports"
    reports.mkdir()
    for ext in HASHES:
        shutil.copyfile(ROOT / "reports" / f"{SOURCE}.{ext}", reports / f"{SOURCE}.{ext}")
    cfg = Settings(_env_file=None, eval_mode="live")
    fake = FakeLLM(
        [
            LLMResponse(
                text='{"verdict":"pass","reason":"Synthetic sensitivity verdict."}',
                tokens_in=33,
                tokens_out=12,
            )
        ]
    )
    assert asyncio.run(sensitivity(cfg, live=False, root=tmp_path)) is None
    assert not (tmp_path / ".cache").exists()
    path = asyncio.run(sensitivity(cfg, live=True, factory=lambda: fake, root=tmp_path))
    doc = json.loads(path.read_bytes())
    assert (
        doc["configuration"]["kind"] == "memory_sensitivity" and doc["configuration"]["synthetic"]
    )
    assert doc["configuration"]["source_sha256"] == HASHES
    assert path.parent == reports / "sensitivity" and "memory_plan_uplift" not in doc["metrics"]
    assert doc["results"][0]["verdict"] == "pass"
    with pytest.raises(FileExistsError):
        asyncio.run(sensitivity(cfg, live=True, factory=lambda: fake, root=tmp_path))
    for ext, digest in HASHES.items():
        assert sha256((reports / f"{SOURCE}.{ext}").read_bytes()).hexdigest() == digest
