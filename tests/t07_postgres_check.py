"""Cross-process trace verification on an isolated local PostgreSQL database."""

import argparse
import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from hashlib import sha256
from itertools import count
from pathlib import Path
from threading import Event

import httpx
from psycopg import connect, sql
from sqlalchemy import inspect
from sqlalchemy.orm import sessionmaker
from test_approval_lifecycle import DELIVERY_CONFIRMATION, DELIVERY_GOAL, delivery_plan
from test_graph import EMAIL, accepted, finish, tool, write
from test_t07_api import approval_barrier_gap, decode, read_available
from test_t07_trace import NOW

from conductor.api.main import create_app
from conductor.config.settings import Settings
from conductor.db.models import ActiveSegmentRow, ApprovalRow, Base, TaskRow, TraceEventRow
from conductor.db.session import make_engine
from conductor.llm.base import FakeLLM
from conductor.runtime import FixedClock, FixedIdGenerator
from conductor.schemas import TraceType
from conductor.tools.approval import approved_call, arguments_hash
from conductor.tools.schemas import SendEmailInput
from conductor.trace.read import committed

LEGACY_MAIL = "legacy-only@example.test"


def seed(database, root):
    maintenance = database.set(drivername="postgresql", database="postgres")
    with connect(
        maintenance.render_as_string(hide_password=False), autocommit=True, connect_timeout=5
    ) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database.database)))
        print("PostgreSQL", conn.info.server_version, database.database)
    root.mkdir(parents=True)
    engine = make_engine(database)
    try:
        legacy = (TaskRow, TraceEventRow, ApprovalRow, ActiveSegmentRow)
        Base.metadata.create_all(engine, tables=[model.__table__ for model in legacy])
        assert set(inspect(engine).get_table_names()) == {model.__tablename__ for model in legacy}
        with sessionmaker(engine).begin() as session:
            session.add(
                TaskRow(
                    id="legacy",
                    goal="Legacy trace migration probe",
                    user_id="demo",
                    use_memory=False,
                    status="completed",
                    created_at=NOW,
                )
            )
            session.flush()
            session.add(
                TraceEventRow(
                    id="legacy-tool",
                    task_id="legacy",
                    seq=7,
                    ts=NOW,
                    type="tool_call",
                    name="read_file",
                    status="ok",
                    input=None,
                    output=LEGACY_MAIL,
                    meta={},
                )
            )
    finally:
        engine.dispose()


def concurrent_writes(tasks, key):
    recorder = tasks.trace
    parent = recorder.root(key)
    first = tasks.event(key, TraceType.NODE, "before_commit", parent_id=parent)
    next_task = tasks.event("legacy", TraceType.NODE, "after_commit")
    inserted, release, second_started = Event(), Event(), Event()
    before = committed(recorder, key, 0)

    def slow():
        with tasks.sessions.begin() as session:
            recorder.append(session, first)
            inserted.set()
            assert release.wait(10)

    def fast():
        second_started.set()
        tasks.record(next_task)

    with ThreadPoolExecutor(4) as workers:
        hold = workers.submit(slow)
        try:
            assert inserted.wait(10)
            later = workers.submit(fast)
            assert second_started.wait(10)
            assert committed(recorder, key, 0) == before
            assert not committed(recorder, "legacy", 0)
        finally:
            release.set()
        hold.result()
        later.result()
        extra = [tasks.event(key, TraceType.NODE, "parallel", parent_id=parent) for _ in range(12)]
        list(workers.map(tasks.record, extra))
    left = next(item for item in committed(recorder, key, 0) if item.data.get("id") == first.id)
    (right,) = committed(recorder, "legacy", 0)
    assert int(left.cursor[2:]) < int(right.cursor[2:])
    rows = recorder.events(key)
    assert [row.seq for row in rows] == list(range(1, len(rows) + 1))
    assert sum(row.name == "parallel" for row in rows) == 12


async def exercise(name, database, root):
    proposal = {**EMAIL, "to": "ops@example.test"}
    replacement = "Owner-authorized replacement body\nPreserve these exact bytes."
    effective = {**proposal, "body": replacement}
    script = (
        [
            delivery_plan(qualified=True, successfully=True),
            write("Trace verification report"),
            finish(),
            accepted(),
            tool("send_email", **proposal),
        ]
        if name == "pause"
        else [finish(DELIVERY_CONFIRMATION, email_only=True), accepted()]
    )
    fake = FakeLLM(script)
    app = create_app(
        memory_enabled=False,
        settings=Settings(
            _env_file=None,
            cache_dir=root / "cache",
            tools_mode="fixture",
            eval_mode="live",
            llm_provider="gemini",
            gemini_model="gemini-3.5-flash-lite",
            gemini_api_key=None,
            groq_api_key=None,
            tavily_api_key=None,
        ),
        database_url=database,
        factory=lambda: fake,
        workspace=root / "workspace",
        clock=FixedClock(NOW),
        ids=FixedIdGenerator(f"{name}-{i}" for i in count()),
    )
    async with app.router.lifespan_context(app):
        runner = app.state.task_service
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://fixture"
        ) as client:
            legacy = (await client.get("/tasks/legacy/trace")).json()
            assert LEGACY_MAIL not in json.dumps(legacy)
            with runner.tasks.sessions() as session:
                assert session.get(TraceEventRow, "legacy-tool").output == LEGACY_MAIL
            if name == "pause":
                response = await client.post("/tasks", json={"goal": DELIVERY_GOAL})
                response.raise_for_status()
                key = response.json()["id"]
                await asyncio.gather(*tuple(runner.active))
                assert (await client.get(f"/tasks/{key}")).json()["status"] == "awaiting_approval"
                assert not list((root / "workspace" / "outbox").glob("*.json"))
                report = (root / "workspace" / key / "report.md").read_bytes()
                await asyncio.to_thread(concurrent_writes, runner.tasks, key)
                task_prefix = await read_available(runner, key)
                global_prefix = await read_available(runner, None)
                assert task_prefix[-1][0].startswith("e:") and global_prefix[-1][1] == "status"
                (root / "pause.json").write_text(
                    json.dumps(
                        {
                            "key": key,
                            "report_digest": sha256(report).hexdigest(),
                            "task_prefix": task_prefix,
                            "global_prefix": global_prefix,
                        }
                    ),
                    encoding="utf-8",
                )
                print(
                    "Paused and verified concurrent commit order",
                    key,
                    "task cursor",
                    task_prefix[-1][0],
                )
                return
            recorded = json.loads((root / "pause.json").read_text(encoding="utf-8"))
            key = recorded["key"]
            assert (await client.get(f"/tasks/{key}")).json()["status"] == "awaiting_approval"
            old_task = [tuple(item) for item in recorded["task_prefix"]]
            old_global = [tuple(item) for item in recorded["global_prefix"]]
            assert await read_available(runner, key) == old_task
            assert await read_available(runner, None) == old_global
            (approval,) = (
                await client.get("/approvals", params={"task_id": key, "status": "pending"})
            ).json()
            response = await client.post(
                f"/approvals/{approval['id']}", json={"decision": "modify", "payload": effective}
            )
            response.raise_for_status()
            await asyncio.gather(*tuple(runner.active))
            tail = decode(
                (
                    await client.get(
                        f"/tasks/{key}/events", headers={"Last-Event-ID": old_task[-1][0]}
                    )
                ).text
            )
            all_task = decode((await client.get(f"/tasks/{key}/events")).text)
            assert all_task == old_task + tail
            assert len({cursor for cursor, _, _ in all_task}) == len(all_task)
            resumed_at = approval_barrier_gap(runner, all_task)
            gap_left, gap_right = all_task[resumed_at - 1][0], all_task[resumed_at][0]
            replay = await client.get(f"/tasks/{key}/events", headers={"Last-Event-ID": gap_left})
            assert decode(replay.text) == all_task[resumed_at:]
            global_tail = await read_available(runner, None, old_global[-1][0])
            assert await read_available(runner, None) == old_global + global_tail
            assert [data["status"] for _, kind, data in global_tail if kind == "approval"] == [
                "resolved"
            ]
            task = (await client.get(f"/tasks/{key}")).json()
            assert task["status"] == "completed" and task["error"] is None
            assert not task["warnings"] and all(s["status"] == "done" for s in task["subtasks"])
            report = (root / "workspace" / key / "report.md").read_bytes()
            assert sha256(report).hexdigest() == recorded["report_digest"]
            assert task["result"].encode() == report
            assert task["totals"]["tokens_in"] == 70 and task["totals"]["tokens_out"] == 21
            billable = [row for row in runner.tasks.trace.events(key) if row.meta.get("billable")]
            assert len(fake.requests) == 2 and len(billable) == 7
            assert sum(row.tokens_in for row in billable) == 70
            assert sum(row.tokens_out for row in billable) == 21
            assert task["totals"]["cost_usd"] == sum(row.cost_usd for row in billable)
            (resolved,) = (await client.get("/approvals", params={"task_id": key})).json()
            assert resolved["id"] == approval["id"] and resolved["decision"] == "modify"
            assert resolved["payload"] == effective
            (artifact,) = (root / "workspace" / "outbox").glob("*.json")
            assert artifact.name == sha256(approval["id"].encode()).hexdigest() + ".json"
            assert json.loads(artifact.read_bytes()) == effective
            checkpoint = await runner.saver.aget_tuple({"configurable": {"thread_id": key}})
            outcome = checkpoint.checkpoint["channel_values"]["outcomes"]["s2"]
            (receipt,) = outcome.deliveries
            assert (
                outcome.attempt == 1 and outcome.delivery_report_hash == recorded["report_digest"]
            )
            assert receipt.arguments.model_dump() == effective
            authorization = receipt.authorization(key, "s2")
            assert (authorization.approval_id, authorization.occurrence) == (approval["id"], "1:1")
            assert approved_call(runner.approvals, authorization, SendEmailInput) == approval["id"]
            original_hash = arguments_hash(SendEmailInput.model_validate(proposal))
            assert (
                approved_call(
                    runner.approvals,
                    replace(authorization, arguments_hash=original_hash),
                    SendEmailInput,
                )
                is None
            )
            lifecycle = []
            for _, kind, data in all_task:
                if kind == "approval":
                    lifecycle.append(data["event_type"])
                elif (
                    kind == "trace" and data["type"] == "tool_call" and data["name"] == "send_email"
                ):
                    lifecycle.append(data["status"])
                    if data["status"] == "ok":
                        assert data["meta"]["approval_id"] == receipt.approval_id
                        assert data["output"] == receipt.receipt.model_dump()
            assert lifecycle == ["escalated", "approval_requested", "approval_resolved", "ok"]
            for payload in (json.dumps(all_task), (await client.get(f"/tasks/{key}/trace")).text):
                assert replacement.splitlines()[0] not in payload and proposal["to"] not in payload
            print(
                "Restart verified",
                key,
                len(all_task),
                "task frames, 70/21 tokens and one modified delivery;",
                "exclusive replay across",
                gap_left,
                "to",
                gap_right,
                "and report",
                recorded["report_digest"],
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("seed", "pause", "resume"))
    parser.add_argument("suffix", type=int)
    args = parser.parse_args()
    if args.suffix < 1:
        raise SystemExit("Use a positive unused suffix.")
    dbname = f"conductor_t07_verify_{args.suffix}"
    local = Settings(_env_file=None).database_url
    if local.host not in ("localhost", "127.0.0.1", "::1"):
        raise SystemExit("Verification requires a local PostgreSQL server.")
    database = local.set(database=dbname)
    root = Path(".cache") / dbname
    if args.phase == "seed":
        seed(database, root)
    else:
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            runner.run(exercise(args.phase, database, root))
