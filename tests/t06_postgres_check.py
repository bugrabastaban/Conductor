"""Isolated cross-process approval verification. No upstream provider requests."""

import argparse
import asyncio
import json
import os
from hashlib import sha256
from pathlib import Path

import httpx
from psycopg import connect, sql
from test_graph import EMAIL, accepted, draft, finish, sub, tool, write

from conductor.api.main import create_app
from conductor.config.settings import Settings
from conductor.db.tasks import Tasks
from conductor.llm.base import FakeLLM


async def phase(name, root, database):
    script = (
        [
            draft(sub(1, tools=["send_email"])),
            write("Verified offline incident report."),
            tool("send_email", **EMAIL),
        ]
        if name == "pause"
        else [finish(), accepted()]
        if name == "finish"
        else []
    )
    fake = FakeLLM(script)
    cfg = Settings(
        _env_file=None,
        cache_dir=root / "cache",
        tools_mode="fixture",
        eval_mode="live",
        llm_provider="gemini",
        gemini_api_key=None,
        groq_api_key=None,
        tavily_api_key=None,
    )
    app = create_app(
        settings=cfg, database_url=database, workspace=root / "workspace", factory=lambda: fake
    )
    if name == "crash":
        original = Tasks.record

        def after_publication(self, event):
            original(self, event)
            if event.name == "send_email" and event.status == "ok":
                os._exit(73)

        Tasks.record = after_publication
    async with app.router.lifespan_context(app):
        runner = app.state.task_service
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://fixture"
        ) as client:
            if name == "pause":
                r = await client.post(
                    "/tasks",
                    json={"goal": "Prepare an offline incident report and simulate its delivery."},
                )
                r.raise_for_status()
                key = r.json()["id"]
                (root / "task-id").write_text(key)
            else:
                key = (root / "task-id").read_text()
            await asyncio.gather(*runner.active)
            task = (await client.get("/tasks/" + key)).json()
            records = (await client.get("/approvals", params={"task_id": key})).json()
            (approval,) = records
            if name in ("pause", "resolve"):
                assert task["status"] == "awaiting_approval" and approval["status"] == "pending"
                assert not (root / "workspace" / "outbox").exists()
                if name == "resolve":
                    runner.fill = lambda: None  # Lose the volatile wakeup after SQL commits.
                    r = await client.post(
                        "/approvals/" + approval["id"], json={"decision": "approve"}
                    )
                    assert r.status_code == 200
                    assert (await client.get("/tasks/" + key)).json()["status"] == "queued"
            elif name == "finish":
                assert task["status"] == "completed" and approval["decision"] == "approve", task[
                    "error"
                ]
                (artifact,) = list((root / "workspace" / "outbox").glob("*.json"))
                assert artifact.stem == sha256(approval["id"].encode()).hexdigest()
                assert json.loads(artifact.read_text()) == EMAIL
                assert (root / "workspace" / key / "report.md").read_text() == task["result"]
                assert task["totals"]["tokens_in"] == 50 and task["totals"]["tokens_out"] == 15
                events = runner.tasks.tool_events(key)
                assert len([e for e in events if e.meta.get("approval_id") == approval["id"]]) == 1
            else:
                raise AssertionError("Crash injection point was not reached")
            print(name, key, approval["id"], task["status"], "verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("create", "pause", "resolve", "crash", "finish"))
    parser.add_argument("suffix", type=int)
    args = parser.parse_args()
    dbname = f"conductor_t06_verify_{args.suffix}"
    root = Path(".cache") / dbname
    local = Settings().database_url
    if local.host not in ("localhost", "127.0.0.1", "::1"):
        raise SystemExit("Verification requires a local PostgreSQL server.")
    if args.phase == "create":
        with connect(
            local.set(drivername="postgresql", database="postgres").render_as_string(
                hide_password=False
            ),
            autocommit=True,
            connect_timeout=5,
        ) as conn:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(dbname)))
            print("PostgreSQL", conn.info.server_version, dbname)
        root.mkdir(parents=True)
    else:
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            runner.run(phase(args.phase, root, local.set(database=dbname)))
