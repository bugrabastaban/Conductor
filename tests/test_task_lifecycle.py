import asyncio
import json
from contextlib import nullcontext
from datetime import UTC, datetime
from itertools import count

import httpx
import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import select, update
from sqlalchemy.orm import sessionmaker
from test_graph import EMAIL, GOAL, REPORT, accepted, draft, finish, sub, tool, write
from test_llm import Clock as RetryClock

from conductor import cli
from conductor.api.main import create_app
from conductor.config.settings import Settings
from conductor.db.models import ApprovalRow, TaskRow, TraceEventRow
from conductor.db.session import create_tables, make_engine
from conductor.db.tasks import Tasks
from conductor.graph.service import TaskService
from conductor.llm.base import FakeLLM, ProviderError
from conductor.llm.live import LiveCalls
from conductor.runtime import FixedClock, FixedIdGenerator
from conductor.schemas import TaskCreate


@pytest.mark.parametrize(
    "status,broken_sink", [(429, None), (503, None), (503, "trace"), (429, "log")]
)
def test_planner_exhaustion_persists_safe_terminal_diagnostic(
    tmp_path, caplog, monkeypatch, status, broken_sink
):
    import logging

    cfg = config(tmp_path)
    engine = make_engine(f"sqlite:///{(tmp_path / 'db').as_posix()}")
    create_tables(engine)
    tasks = Tasks(
        sessionmaker(engine),
        FixedClock(datetime(2026, 1, 1, tzinfo=UTC)),
        FixedIdGenerator(f"id-{i}" for i in count()),
    )
    sentinel = "secret-sentinel@example.test"
    error = ProviderError(status, sentinel)
    error.args = (sentinel,)
    fake = FakeLLM([error] * 4)
    clock = RetryClock()
    saver = InMemorySaver()
    runner = TaskService(
        tasks,
        cfg,
        clock.layer(cfg.cache_dir, rpm={"gemini": 10}),
        lambda: fake,
        saver,
        tmp_path / "workspace",
        lambda: clock.now,
    )
    tasks.create(TaskCreate(goal="Investigate " + sentinel))
    task = tasks.claim()

    def broken(*args, **kwargs):
        raise RuntimeError(sentinel)

    if broken_sink == "trace":
        monkeypatch.setattr(tasks, "record_terminal_error", broken)
    if broken_sink == "log":
        monkeypatch.setattr(logging.getLogger("conductor.graph.service"), "error", broken)
    asyncio.run(runner.run(task))
    result = tasks.get(task.id)
    assert (result.status, result.error, result.plan) == ("failed", "execution_failed", None)
    assert result.totals.tokens_in == result.totals.tokens_out == result.totals.cost_usd == 0
    assert len(fake.requests) == 4 and clock.sleeps == [1.25, 2.25, 4.25]
    diagnostic = dict(
        stage="plan",
        provider="gemini",
        model=cfg.llm_model,
        reason="attempt_limit",
        attempts_made=4,
        last_http_status=status,
    )
    records = [r for r in caplog.records if r.name == "conductor.graph.service"]
    assert [r.diagnostic for r in records] == ([] if broken_sink == "log" else [diagnostic])
    assert sentinel not in caplog.text
    with tasks.sessions() as session:
        events = session.scalars(
            select(TraceEventRow).where(TraceEventRow.name == "provider_retry_exhausted")
        ).all()
        assert [(e.task_id, e.type, e.name, e.meta) for e in events] == (
            []
            if broken_sink == "trace"
            else [(task.id, "error", "provider_retry_exhausted", diagnostic)]
        )
    checkpoint = saver.get_tuple({"configurable": {"thread_id": task.id}})
    assert [value for _, channel, value in checkpoint.pending_writes if channel == "__error__"] == [
        f"RetryExhausted('attempt_limit', 4, {status})"
    ]
    engine.dispose()


def config(path, **kwargs):
    return Settings(
        _env_file=None,
        cache_dir=path / "cache",
        gemini_api_key=None,
        groq_api_key=None,
        tavily_api_key=None,
        llm_provider="gemini",
        gemini_model="gemini-3.5-flash-lite",
        gemini_rpm=1000,
        eval_mode="live",
        tools_mode="fixture",
        **kwargs,
    )


def make_app(path):
    fake = FakeLLM(
        [
            draft(sub(1, tools=["send_email"])),
            write(REPORT + " Ask team@example.com."),
            tool("send_email", **EMAIL),
            finish(),
            accepted(),
        ]
    )
    return create_app(
        memory_enabled=False,
        settings=config(path),
        database_url=f"sqlite:///{(path / 'offline.db').as_posix()}",
        workspace=path / "workspace",
        factory=lambda: fake,
        clock=FixedClock(datetime(2026, 1, 1, tzinfo=UTC)),
        ids=FixedIdGenerator(f"id-{i}" for i in count()),
    )


def test_cli_runs_through_api_and_persists_verified_report(tmp_path, monkeypatch, capsys):
    app = make_app(tmp_path)
    with TestClient(app) as client:
        assert client.get("/tasks/missing").status_code == 404
        assert client.post("/tasks", json={"goal": "short"}).status_code == 422

        class OfflineClient:
            def post(self, *args, **kwargs):
                response = client.post(*args, **kwargs)
                assert response.status_code == 201 and response.json()["status"] == "queued"
                return response

            def get(self, *args, **kwargs):
                # Wait on the service event loop without polling or wall-clock sleeps.
                async def drain():
                    workers = tuple(app.state.task_service.active)
                    if workers:
                        await asyncio.gather(*workers)

                client.portal.call(drain)
                pending = client.get("/approvals?status=pending").json()
                if pending:
                    assert (
                        client.post(
                            "/approvals/" + pending[0]["id"], json={"decision": "approve"}
                        ).status_code
                        == 200
                    )
                    client.portal.call(drain)
                return client.get(*args, **kwargs)

        monkeypatch.setattr(cli.httpx, "Client", lambda **_: nullcontext(OfflineClient()))
        assert cli.main(["run", GOAL]) == 0
        document = json.loads(capsys.readouterr().out)
        task_id = document["id"]
        assert document["status"] == "completed"
        artifact = tmp_path / "workspace" / task_id / "report.md"
        assert document["result"] == artifact.read_text()
        assert REPORT in document["result"] and "team@example.com" not in document["result"]
        assert document["totals"]["tokens_in"] == 50 and document["totals"]["tokens_out"] == 15
        assert client.get("/tasks", params={"status": "completed", "limit": 1}).json() == [document]
        assert client.get("/tasks", params={"cursor": task_id}).json() == []
        with app.state.sessions() as session:
            events = session.scalars(
                select(TraceEventRow)
                .where(
                    TraceEventRow.type.in_(("tool_call", "approval_requested", "approval_resolved"))
                )
                .order_by(TraceEventRow.seq)
            ).all()
            assert [(e.name, e.status) for e in events] == [
                ("write_file", "ok"),
                ("send_email", "escalated"),
                ("sensitive_tool", "escalated"),
                ("sensitive_tool", "ok"),
                ("send_email", "ok"),
            ]
            assert session.scalars(select(ApprovalRow)).one().decision == "approve"
            assert "team@example.com" not in str([e.input for e in events])
        assert len(list((tmp_path / "workspace" / "outbox").glob("*.json"))) == 1


def test_cli_backend_unavailable_never_starts_service(monkeypatch, capsys):
    def unavailable(*args, **kwargs):
        raise httpx.ConnectError("No backend")

    monkeypatch.setattr(httpx.Client, "post", unavailable)
    assert cli.main(["run", GOAL]) == 1
    assert json.loads(capsys.readouterr().err)["error"] == "task_api_unavailable"


def test_queue_isolation_shutdown_recovery(tmp_path):
    async def scenario():
        engine = make_engine(f"sqlite:///{(tmp_path / 'db').as_posix()}")
        create_tables(engine)
        sessions = sessionmaker(engine)
        tasks = Tasks(
            sessions,
            FixedClock(datetime(2026, 1, 1, tzinfo=UTC)),
            FixedIdGenerator(f"id-{i}" for i in count()),
        )
        entered = asyncio.Event()
        release = asyncio.Event()
        cancelled = asyncio.Event()

        class BlockingFake:
            async def generate(self, request):
                if not entered.is_set():
                    entered.set()
                    try:
                        await release.wait()
                    finally:
                        cancelled.set()
                if request.response_schema.__name__ == "ReviewCriteria":
                    return await FakeLLM([accepted()]).generate(request)
                script = (
                    draft(sub(1))
                    if len(request.messages) == 2 and request.response_schema.__name__ == "Plan"
                    else write()
                    if len(request.messages) == 2
                    else finish()
                )
                return await FakeLLM([script]).generate(request)

        fake = BlockingFake()
        cfg = config(tmp_path, max_concurrent_tasks=1)

        def runner():
            return TaskService(
                tasks,
                cfg,
                LiveCalls(cfg.cache_dir, {"gemini": 1000}),
                lambda: fake,
                InMemorySaver(),
                tmp_path / "ws",
            )

        first = runner()
        first.start()
        a = first.submit(TaskCreate(goal=GOAL))
        await asyncio.wait_for(entered.wait(), 5)
        b = first.submit(TaskCreate(goal=GOAL + " Next."))
        waiting = tasks.create(TaskCreate(goal=GOAL))
        running = tasks.create(TaskCreate(goal=GOAL))
        with sessions.begin() as session:
            session.execute(
                update(TaskRow).where(TaskRow.id == waiting.id).values(status="awaiting_approval")
            )
            session.execute(
                update(TaskRow).where(TaskRow.id == running.id).values(status="running")
            )
        assert len(first.active) == 1 and tasks.get(b.id).status == "queued"
        await first.close()
        assert cancelled.is_set()
        assert tasks.get(a.id).status == "planning"
        second = runner()
        second.start()
        await asyncio.gather(*second.active)
        assert tasks.get(a.id).error == tasks.get(running.id).error == "interrupted"
        assert tasks.get(waiting.id).status == "awaiting_approval"
        assert tasks.get(b.id).status == "completed"
        assert (tmp_path / "ws" / b.id / "report.md").is_file() and not (
            tmp_path / "ws" / a.id
        ).exists()
        assert await second.saver.aget_tuple({"configurable": {"thread_id": b.id}})
        assert await second.saver.aget_tuple({"configurable": {"thread_id": a.id}}) is None
        await second.close()
        engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize("phase", ["specialist", "review", "retry", "revision"])
def test_timeout_prevents_late_tool_and_terminal_mutations(tmp_path, phase):
    async def scenario():
        engine = make_engine(f"sqlite:///{(tmp_path / 'db').as_posix()}")
        create_tables(engine)
        tasks = Tasks(
            sessionmaker(engine),
            FixedClock(datetime(2026, 1, 1, tzinfo=UTC)),
            FixedIdGenerator(f"id-{i}" for i in count()),
        )
        clock = [0]

        class ExpiringFake:
            async def generate(self, request):
                if request.response_schema.__name__ == "Plan":
                    return await FakeLLM([draft(sub(1))]).generate(request)
                if request.response_schema.__name__ == "ReviewCriteria":
                    if phase == "review":
                        clock[0] = 2
                    from test_review_graph import rejected

                    reply = rejected() if phase == "revision" else accepted()
                else:
                    job = json.loads(request.messages[1].content.split("\n", 1)[1])
                    if phase == "specialist" or job["attempt"] == 2:
                        clock[0] = 2
                    reply = finish() if phase == "retry" or len(request.messages) > 2 else write()
                return await FakeLLM([reply]).generate(request)

        cfg = config(tmp_path, task_timeout_s=1)
        runner = TaskService(
            tasks,
            cfg,
            LiveCalls(cfg.cache_dir, {"gemini": 100}),
            ExpiringFake,
            InMemorySaver(),
            tmp_path / "ws",
            lambda: clock[0],
        )
        runner.start()
        task = runner.submit(TaskCreate(goal=GOAL))
        await asyncio.gather(*runner.active)
        assert tasks.get(task.id).error == "timeout"
        tasks.progress(task.id, {"result": "late"}, 0, final=True)
        assert tasks.get(task.id).error == "timeout" and tasks.get(task.id).result is None
        assert not (tmp_path / "ws" / task.id / "report.md").exists()
        await runner.close()
        engine.dispose()

    asyncio.run(scenario())
