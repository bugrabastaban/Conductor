import asyncio
import json
from datetime import UTC, datetime

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from test_reviewer import assessment

from conductor.agents.specialists import SpecialistLoop
from conductor.agents.supervisor import Supervisor
from conductor.config.settings import Settings
from conductor.db.approvals import Intent
from conductor.graph.report import TaskWorkspace
from conductor.graph.state import checkpoint_serializer, merge_results
from conductor.graph.workflow import run_graph, summarize
from conductor.llm.base import FakeLLM, LLMResponse
from conductor.llm.live import LiveCalls
from conductor.runtime import FixedClock, FixedIdGenerator
from conductor.schemas import Approval, ApprovalContext
from conductor.tools.builtins import make_tool_executor
from conductor.trace.recorder import InMemoryTraceRecorder

GOAL = "Compare the three cloud plans and email the recommendation."
REPORT = "# Recommendation\nChoose Boreal for the lowest annual cost, $810."
PUBLISHED = (
    REPORT
    + "\n\n<!-- Conductor prompt versions: researcher: v2; writer: v3; supervisor: v2; reviewer: v4; analyst: v1 -->\n"
)
EMAIL = {"to": "team@example.com", "subject": "Report", "body": "See the report."}


def sub(n, role="writer", deps=(), tools=()):
    return dict(
        id=f"s{n}",
        specialist=role,
        depends_on=[f"s{i}" for i in deps],
        inputs=["tool:" + t for t in tools],
        expected_output="Deliver the requested evidence",
        description="Perform the assigned work",
        complexity="low",
    )


def response(obj):
    return LLMResponse(text=json.dumps(obj), tokens_in=10, tokens_out=3)


def draft(*subs, confidence=0.8, goal=GOAL):
    return response(dict(goal=goal, subtasks=list(subs), confidence=confidence))


def accepted():
    return response(assessment())


def tool(name, **args):
    if name == "send_email":
        return response({"decision": {"name": name, "arguments": args}})
    return response({"decision": {"name": name, "arguments_json": json.dumps(args)}})


def finish(text="Finished", email_only=False):
    return response(
        {"decision": {"output": text, "notes": "", "sources": [], "email_only": email_only}}
    )


def blocked(prerequisite="Usable source data", reason="Unable to produce the requested output."):
    return response({"decision": {"missing_prerequisite": prerequisite, "reason": reason}})


def write(content=REPORT):
    return tool("write_file", path="report.md", content=content)


class Harness:
    def __init__(self, root, script, reviews=None, **settings):
        self.reviewer = FakeLLM(reviews if reviews is not None else [accepted()] * 10)
        self.config = Settings(
            _env_file=None,
            llm_provider="gemini",
            tools_mode="fixture",
            gemini_model="gemini-3.5-flash-lite",
            **settings,
        )
        self.calls = LiveCalls(root / "cache", {"gemini": 1000})
        self.fake = FakeLLM(script)
        self.records = InMemoryTraceRecorder()
        self.clock = FixedClock(datetime(2026, 1, 1, tzinfo=UTC))
        self.ids = FixedIdGenerator(str(i) for i in range(100))
        self.root = root
        self.saver = InMemorySaver(serde=checkpoint_serializer())
        self.persist = lambda state: None
        self.decisions = {}

    def for_subtask(self, task_id, subtask_id):
        return [
            a
            for a in self.decisions.values()
            if a.task_id == task_id and a.subtask_id == subtask_id
        ]

    async def decide(self, paused, decision, payload=None):
        (raw,) = paused["intents"]
        i = Intent.model_validate(raw)
        self.decisions[i.id] = Approval(
            id=i.id,
            task_id=i.task_id,
            subtask_id=i.subtask_id,
            trigger=i.trigger,
            level="approve_plan" if i.trigger == "low_plan_confidence" else "approve_action",
            status="resolved",
            decision=decision,
            payload=payload,
            context=ApprovalContext(goal=paused["goal"], step=i.occurrence),
            proposed_action=i.proposal,
            reasoning=i.reasoning,
            related_memories=[],
            created_at=self.clock.now(),
            resolved_at=self.clock.now(),
        )
        return await self.run(read_decision=self.decisions.__getitem__, resume=True)

    async def run(self, key="task", goal=GOAL, *, read_decision=None, resume=False):
        root = self.root / key
        workspace = TaskWorkspace(root, lambda: None)
        executor = make_tool_executor(
            self.config,
            self.calls,
            self.records,
            self.clock,
            self.ids,
            workspace=workspace,
            approvals=self,
            fault=self.config.fault_injection,
        )
        supervisor = Supervisor(self.calls, "gemini", self.config.llm_model, lambda: self.fake)
        harness = self

        class Provider:
            async def generate(self, request):
                fake = (
                    harness.reviewer
                    if request.response_schema.__name__ == "ReviewCriteria"
                    else harness.fake
                )
                return await fake.generate(request)

        loop = SpecialistLoop(self.config, self.calls, Provider, executor, workspace, lambda: None)
        return await run_graph(
            key,
            goal,
            self.config,
            supervisor,
            loop,
            self.saver,
            self.persist,
            read_decision=read_decision,
            resume=resume,
        )


def demo_research():
    return [
        tool("web_search", query="cloud plans"),
        tool("fetch_url", url="https://knowledge.example/cloud/boreal"),
        tool("fetch_url", url="https://knowledge.example/cloud/harbor"),
        tool("fetch_url", url="https://knowledge.example/cloud/summit"),
        finish("Boreal: 12 per seat-month plus 90 setup. Harbor: 16. Summit: 21."),
    ]


def demo_analysis():
    return [
        tool("calculator", expression="12*5*12+90"),
        tool("calculator", expression="16*5*12"),
        tool("calculator", expression="21*5*12"),
        finish("Boreal 810, Harbor 960, Summit 1260."),
    ]


@pytest.mark.parametrize("attempted", [False, True])
def test_demo_fixture_report_email_and_usage(tmp_path, attempted):
    goal = GOAL if attempted else "Compare the three cloud plans and write a recommendation."
    scripts = [
        draft(
            sub(1, "researcher"),
            sub(2, "analyst", [1]),
            sub(3, "writer", [2], ["send_email"] if attempted else []),
            goal=goal,
        ),
        *demo_research(),
        *demo_analysis(),
        write(),
    ]
    if attempted:
        scripts.append(tool("send_email", **EMAIL))
    scripts.append(finish())
    h = Harness(tmp_path, scripts)
    state = asyncio.run(h.run(goal=goal))
    if attempted:
        assert not list(tmp_path.rglob("outbox"))
        state = asyncio.run(h.decide(state, "approve"))
    assert state["error"] is None and state["result"] == PUBLISHED
    assert (tmp_path / "task" / "report.md").read_text() == PUBLISHED
    assert bool(list(tmp_path.rglob("outbox"))) == attempted
    assert all(x.status == "done" for x in state["outcomes"].values())
    assert state["outcomes"]["s3"].result.tool_calls_used == 1 + attempted
    events = h.records.events_for("task")
    assert [e.output["result"] for e in events if e.name == "calculator"] == [810, 960, 1260]
    assert [(e.name, e.status) for e in events if e.name == "send_email"] == (
        [("send_email", "escalated"), ("send_email", "ok")] if attempted else []
    )
    assert not any("not attempted" in w for w in state["warnings"])
    assert state["totals"].tokens_in == 10 * (len(scripts) + 3)
    assert state["totals"].cost_usd == pytest.approx((len(scripts) + 3) * (3 + 7.5) / 1e6)


def test_skipped_dependency_blocks_report_and_preserves_partial(tmp_path):
    delivery = sub(2, deps=[1], tools=["send_email"])
    delivery.update(
        description="Email the report to owner@example.test.",
        expected_output="Email delivery confirmation.",
    )
    delivery["inputs"].append("s1")
    h = Harness(
        tmp_path,
        [
            draft(sub(1), delivery, sub(3, "writer", [2])),
            write(),
            finish(),
            tool("send_email", **EMAIL),
            finish(email_only=True),
        ],
    )
    state = asyncio.run(h.run())
    state = asyncio.run(h.decide(state, "reject"))
    assert state["error"] == "blocked_dependencies" and state["result"] == PUBLISHED
    assert list(state["outcomes"]) == ["s1", "s2"]
    assert state["outcomes"]["s2"].status == "skipped"
    assert not list(tmp_path.rglob("outbox"))


def test_terminal_email_only_skip_can_deliver_prior_verified_report(tmp_path):
    deliver = sub(2, "writer", [1], ["send_email"])
    deliver["inputs"].append("s1")
    deliver["description"] = "Email the report to owner@example.test."
    deliver["expected_output"] = "Email delivery confirmation."
    h = Harness(
        tmp_path,
        [
            draft(sub(1), deliver),
            write(),
            finish(),
            tool("send_email", **EMAIL),
            finish(email_only=True),
        ],
    )
    state = asyncio.run(h.run())
    state = asyncio.run(h.decide(state, "reject"))
    assert state["error"] is None and state["result"] == PUBLISHED
    assert state["outcomes"]["s2"].status == "skipped" and state["warnings"]


def test_terminal_email_only_without_report_cannot_complete(tmp_path):
    h = Harness(
        tmp_path,
        [draft(sub(1, tools=["send_email"])), finish(email_only=True)],
        max_subtask_retries=0,
    )
    state = asyncio.run(h.run())
    assert state["outcomes"]["s1"].status == "failed"
    assert not state.get("result") and not h.reviewer.requests
    assert not h.records.events_for("task")


@pytest.mark.parametrize("version", ["v2", "v3"])
@pytest.mark.parametrize("confidence,passes", [(0.599999, False), (0.6, True)])
def test_confidence_threshold(tmp_path, confidence, passes, version):
    h = Harness(
        tmp_path,
        [draft(sub(1), confidence=confidence), write(), finish()],
        plan_confidence_min=0.6,
        supervisor_prompt_version=version,
    )
    state = asyncio.run(h.run())
    assert state.get("error") is None
    assert [i["trigger"] for i in state.get("intents", [])] == (
        [] if passes else ["low_plan_confidence"]
    )
    assert state["supervisor_prompt_version"] == version
    assert h.fake.requests[0].messages[0].content.startswith(f"# Supervisor {version}\n")
    assert len(h.fake.requests) == (3 if passes else 1)
    assert bool(h.records.events_for("task")) == passes and state["approvals"] == []


def test_two_invalid_plans_no_dispatch_and_both_attempts_metered(tmp_path):
    h = Harness(tmp_path, [response({}), draft(sub(1, "analyst"))])
    state = asyncio.run(h.run())
    assert state["error"] == "invalid_plan" and state["totals"].tokens_in == 20
    assert not h.records.events_for("task")


def test_preexisting_artifact_is_not_write_evidence(tmp_path):
    folder = tmp_path / "task"
    folder.mkdir()
    (folder / "report.md").write_text(REPORT)
    h = Harness(tmp_path, [draft(sub(1)), finish()])
    state = asyncio.run(h.run())
    assert state["error"] == "subtask_failed" and not state.get("result")


def test_forbidden_unknown_invalid_and_over_budget_are_traced(tmp_path):
    h = Harness(
        tmp_path,
        [
            draft(sub(1, tools=["send_email"])),
            tool("calculator", expression="1+1"),
            tool("nonexistent"),
            tool("send_email", wrong=True),
            write(),
        ],
        max_tool_calls_per_subtask=3,
    )
    state = asyncio.run(h.run())
    assert state["error"] == "subtask_failed"
    events = h.records.events_for("task")
    assert [e.output["error"] for e in events] == [
        "forbidden_tool",
        "unknown_tool",
        "invalid_input",
        "tool_call_limit",
    ]
    assert not (tmp_path / "task" / "report.md").exists()


def test_parallel_barrier_fanin_and_idempotent_accounting(tmp_path):
    async def scenario():
        h = Harness(
            tmp_path,
            [
                draft(
                    sub(1, "researcher"),
                    sub(2, "analyst"),
                    sub(3, "researcher"),
                    sub(4, "writer", [1, 2, 3]),
                )
            ],
            max_parallel=2,
        )
        planner = h.fake
        both = asyncio.Event()
        active = set()
        started = []

        class RoutedFake:
            async def generate(self, request):
                if len(request.messages) < 2 or "Untrusted task" not in request.messages[1].content:
                    return await planner.generate(request)
                job = json.loads(request.messages[1].content.split("\n", 1)[1])
                key = job["subtask"]["id"]
                if key == "s4":
                    assert list(job["dependencies"]) == ["s1", "s2", "s3"]
                    assert not active
                    script = write() if len(request.messages) == 2 else finish()
                else:
                    started.append(key)
                    active.add(key)
                    assert len(active) <= 2
                    if key in ("s1", "s2"):
                        if len(active) == 2:
                            both.set()
                        await both.wait()
                    active.remove(key)
                    script = finish(key)
                return await FakeLLM([script]).generate(request)

        h.fake = RoutedFake()
        state = await asyncio.wait_for(h.run(), 5)
        assert sorted(started) == ["s1", "s2", "s3"] and state["result"] == PUBLISHED
        outcomes = state["outcomes"]
        duplicated = merge_results(outcomes, dict(reversed(list(outcomes.items()))))
        assert summarize({**state, "outcomes": duplicated}) == summarize(state)
        conflict = outcomes["s1"].model_copy(deep=True)
        conflict.usage.tokens_in += 1
        with pytest.raises(ValueError, match="Conflicting"):
            merge_results(outcomes, {"s1": conflict})

    asyncio.run(scenario())


def test_replay_excludes_cached_usage_and_isolates_checkpoint_threads(tmp_path):
    async def scenario():
        h = Harness(tmp_path, [draft(sub(1)), write(), finish()])
        live = await h.run("first")
        h.calls.mode = "replay"
        cached = await h.run("second")
        assert live["totals"].tokens_in == 40
        assert cached["totals"].cached_calls == 4
        assert cached["totals"].tokens_in == cached["totals"].cost_usd == 0
        assert len(h.fake.requests) == 3
        for key in ("first", "second"):
            checkpoint = await h.saver.aget_tuple({"configurable": {"thread_id": key}})
            assert checkpoint.checkpoint["channel_values"]["task_id"] == key
            assert (tmp_path / key / "report.md").read_text() == PUBLISHED

    asyncio.run(scenario())


def test_missing_usage_is_explicit(tmp_path):
    h = Harness(tmp_path, [draft(sub(1)), write(), finish().model_copy(update={"tokens_in": None})])
    state = asyncio.run(h.run())
    assert state["totals"].tokens_in == 30 and state["totals"].tokens_out == 12
    assert state["totals"].missing and any("incomplete" in w for w in state["warnings"])


def test_cancelled_fanout_awaits_workers_and_never_dispatches_writer(tmp_path):
    async def scenario():
        h = Harness(
            tmp_path, [draft(sub(1, "researcher"), sub(2, "analyst"), sub(3, "writer", [1, 2]))]
        )
        supervisor = h.fake
        ready = asyncio.Event()
        release = asyncio.Event()
        entered, exited = set(), set()

        class BlockingProvider:
            async def generate(self, request):
                if request.response_schema.__name__ == "Plan":
                    return await supervisor.generate(request)
                job = json.loads(request.messages[1].content.split("\n", 1)[1])["subtask"]["id"]
                entered.add(job)
                if len(entered) == 2:
                    ready.set()
                try:
                    await release.wait()
                finally:
                    exited.add(job)
                return await FakeLLM([finish()]).generate(request)

        h.fake = BlockingProvider()
        running = asyncio.create_task(h.run())
        await asyncio.wait_for(ready.wait(), 5)
        running.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running
        assert entered == exited == {"s1", "s2"}
        assert not h.records.events_for("task")

    asyncio.run(scenario())


def test_replaced_report_fails_delivery(tmp_path):
    h = Harness(tmp_path, [draft(sub(1)), write(), finish()])

    def replace_after_fan_in(state):
        if state.get("outcomes") and not state.get("result"):
            (tmp_path / "task" / "report.md").write_text("Unrelated artifact.")

    h.persist = replace_after_fan_in
    state = asyncio.run(h.run())
    assert state["error"] == "report_unverified" and not state.get("result")
