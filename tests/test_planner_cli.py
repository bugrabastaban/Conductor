import asyncio
import json

import pytest

from conductor import cli
from conductor.agents.supervisor import Supervisor
from conductor.config.providers import make_live_calls
from conductor.config.settings import Settings
from conductor.llm.base import FakeLLM, LLMResponse

GOAL = "Write a brief recommendation from the completed evaluation."


def draft(specialist):
    return LLMResponse(
        text=json.dumps(
            {
                "goal": GOAL,
                "confidence": 0.8,
                "subtasks": [
                    {
                        "id": "s1",
                        "description": "Write the final recommendation",
                        "specialist": specialist,
                        "depends_on": [],
                        "inputs": ["goal"],
                        "expected_output": "One paragraph",
                        "complexity": "low",
                    }
                ],
            }
        )
    )


def replay_settings(tmp_path, monkeypatch):
    config = Settings(_env_file=None, cache_dir=tmp_path, eval_mode="replay", llm_provider="gemini")
    monkeypatch.setattr(cli, "Settings", lambda: config)

    def unexpected_provider(settings):
        pytest.fail("Replay cannot initialize a provider")

    monkeypatch.setattr(cli, "make_llm_provider", unexpected_provider)
    return config


def seed(config, *responses):
    fake = FakeLLM(responses)
    live = config.model_copy(update={"eval_mode": "live"})
    supervisor = Supervisor(make_live_calls(live), live.llm_provider, live.llm_model, lambda: fake)
    return asyncio.run(supervisor.plan(GOAL))


def test_cli_prints_replayed_plan_and_validation(tmp_path, monkeypatch, capsys):
    config = replay_settings(tmp_path, monkeypatch)
    seed(config, draft("writer"))
    monkeypatch.setenv("CONDUCTOR_CLI_ARGS", f"plan '{GOAL}'")
    monkeypatch.setattr(cli.sys, "argv", ["conductor"])
    assert cli.main() == 0
    captured = capsys.readouterr()
    document = json.loads(captured.out)
    assert not captured.err
    assert document["plan"]["goal"] == GOAL
    assert document["validation"] == {"valid": True, "errors": [], "attempts": 1}
    assert document["prompt_version"] == "v1"


def test_cli_reports_replay_miss_without_provider(tmp_path, monkeypatch, capsys):
    replay_settings(tmp_path, monkeypatch)
    assert cli.main(["plan", GOAL]) == 1
    assert json.loads(capsys.readouterr().err)["error"] == "replay_cache_miss"


def test_cli_reports_invalid_plan_after_two_cached_attempts(tmp_path, monkeypatch, capsys):
    from conductor.agents.supervisor import InvalidPlan

    config = replay_settings(tmp_path, monkeypatch)
    with pytest.raises(InvalidPlan):
        seed(config, draft("analyst"), draft("researcher"))
    assert cli.main(["plan", GOAL]) == 1
    output = json.loads(capsys.readouterr().out)
    assert output["error"] == "invalid_plan"
    assert output["validation"] == {
        "valid": False,
        "errors": ["Terminal subtask s1 must be assigned to writer."],
    }
