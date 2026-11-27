"""Opt-in local PostgreSQL verification, invoked explicitly outside pytest collection."""

import argparse
import asyncio
from pathlib import Path

import uvicorn
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import Connection
from psycopg.rows import dict_row
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_graph import EMAIL, REPORT, accepted, draft, finish, sub, tool, write

from conductor.api.main import create_app
from conductor.config.settings import Settings
from conductor.db.models import ApprovalRow, TaskRow, TraceEventRow
from conductor.db.session import make_engine
from conductor.graph.state import checkpoint_serializer
from conductor.llm.base import FakeLLM

ROOT = Path(".cache/t04-postgres-check")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=["serve", "lock", "inspect"])
    operation = parser.parse_args().operation
    config = Settings(
        _env_file=None,
        postgres_host="127.0.0.1",
        eval_mode="live",
        tools_mode="fixture",
        llm_provider="gemini",
        gemini_model="gemini-3.5-flash-lite",
        gemini_rpm=1000,
        cache_dir=ROOT / "cache",
        gemini_api_key=None,
        groq_api_key=None,
        tavily_api_key=None,
    )
    url = config.database_url.set(database="conductor_t04_verify")

    class ScriptedProvider:
        async def generate(self, request):
            if request.response_schema.__name__ == "ReviewCriteria":
                return await FakeLLM([accepted()]).generate(request)
            if request.response_schema.__name__ == "Plan":
                decision = draft(sub(1, tools=["send_email"]))
            else:
                decisions = [write(), tool("send_email", **EMAIL), finish()]
                decision = decisions[(len(request.messages) - 2) // 2]
            return await FakeLLM([decision]).generate(request)

    app = create_app(
        memory_enabled=False,
        settings=config,
        database_url=url,
        workspace=ROOT / "workspace",
        factory=ScriptedProvider,
    )
    if operation == "serve":
        uvicorn.run(app, host="127.0.0.1", port=8000, loop="asyncio:SelectorEventLoop")
    elif operation == "lock":

        async def check():
            try:
                async with app.router.lifespan_context(app):
                    raise AssertionError("Second execution service acquired ownership")
            except RuntimeError as exc:
                if "owns this database" not in str(exc):
                    raise

        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            runner.run(check())
        print("Second service refused ownership before startup recovery.")
    else:
        engine = make_engine(url)
        with Session(engine) as session:
            rows = session.scalars(select(TaskRow)).all()
            assert rows, "Submit a task first"
            with Connection.connect(
                url.set(drivername="postgresql").render_as_string(hide_password=False),
                autocommit=True,
                row_factory=dict_row,
            ) as conn:
                saver = PostgresSaver(conn, serde=checkpoint_serializer())
                assert saver.get_tuple({"configurable": {"thread_id": "never-submitted"}}) is None
                for task in rows:
                    snapshot = saver.get_tuple({"configurable": {"thread_id": task.id}})
                    assert snapshot
                    state = snapshot.checkpoint["channel_values"]
                    assert state["task_id"] == task.id and task.status == "completed"
                    assert (
                        task.result
                        == state["result"]
                        == (ROOT / "workspace" / task.id / "report.md").read_text(encoding="utf-8")
                    )
                    assert REPORT in task.result
                    assert state["outcomes"]["s1"].result.tool_calls_used == 2
                    events = session.execute(
                        select(TraceEventRow.name, TraceEventRow.status)
                        .where(TraceEventRow.task_id == task.id)
                        .order_by(TraceEventRow.seq)
                    ).all()
                    assert events == [("write_file", "ok"), ("send_email", "escalated")]
                    print(
                        f"{task.id}: durable checkpoint, verified report, one write and one gated attempt."
                    )
            assert session.scalar(select(func.count()).select_from(ApprovalRow)) == 0
            assert not list((ROOT / "workspace").rglob("outbox"))
        engine.dispose()


if __name__ == "__main__":
    main()
