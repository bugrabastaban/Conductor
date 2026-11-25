import asyncio
import json
from types import SimpleNamespace

import pytest
from t05_fault_check import GOAL, verify
from test_graph import Harness, accepted, draft, finish, sub, tool, write
from test_review_graph import rejected

from conductor.llm.base import FakeLLM


def test_parallel_independent_counters_and_dependency_evidence(tmp_path):
    async def scenario():
        h = Harness(tmp_path, [draft(sub(1, "researcher"), sub(2, "analyst"), sub(3, deps=[1, 2]))])
        planner = h.fake
        started = set()
        both = asyncio.Event()

        class Provider:
            async def generate(self, r):
                if r.response_schema.__name__ == "Plan":
                    return await planner.generate(r)
                job = json.loads(r.messages[1].content.split("\n", 1)[1])
                key = job["subtask"]["id"]
                attempt = job["attempt"]
                if key in ("s1", "s2") and attempt == 1:
                    started.add(key)
                    if len(started) == 2:
                        both.set()
                    await both.wait()
                if key == "s1" and attempt == 1:
                    item = finish("")
                elif key == "s3":
                    assert job["dependencies"]["s1"]["output"] == "s1-2"
                    assert job["dependencies"]["s2"]["output"] == "s2-2"
                    item = write() if len(r.messages) == 2 else finish()
                else:
                    item = finish(f"{key}-{attempt}")
                return await FakeLLM([item]).generate(r)

        class Reviewer:
            async def generate(self, r):
                e = json.loads(r.messages[1].content.split("\n")[1])
                item = rejected() if e["candidate"]["output"] == "s2-1" else accepted()
                return await FakeLLM([item]).generate(r)

        h.fake = Provider()
        h.reviewer = Reviewer()
        state = await asyncio.wait_for(h.run(), 5)
        a, b = [state["outcomes"][key] for key in ("s1", "s2")]
        assert (a.failures, a.review_cycles, b.failures, b.review_cycles) == (1, 0, 0, 1)
        assert state["result"] and not state["error"]

    asyncio.run(scenario())


def test_manual_evidence_checker_requires_observed_fault_and_recovery(tmp_path, capsys):
    h = Harness(
        tmp_path,
        [
            draft(sub(1, "researcher"), sub(2, deps=[1])),
            tool("web_search", query="cloud plans"),
            tool("web_search", query="cloud plans"),
            finish("Pricing"),
            write(),
            finish(),
        ],
        fault_injection={"tool": "web_search", "mode": "error_once"},
    )
    state = asyncio.run(h.run())
    row = SimpleNamespace(id="task", goal=GOAL, result=state["result"], status="completed")
    events = h.records.events_for("task")
    verify(row, state, events, row.result)
    assert "injected web_search error" in capsys.readouterr().out
    with pytest.raises(ValueError, match="did not trigger"):
        verify(row, state, events[1:], row.result)
    with pytest.raises(ValueError, match="Missing successful"):
        verify(row, state, events[:1], row.result)
    with pytest.raises(ValueError, match="differs"):
        verify(row, state, events, "unrelated")
    state["totals"].cached_calls = 1
    with pytest.raises(ValueError, match="fresh cache"):
        verify(row, state, events, row.result)
