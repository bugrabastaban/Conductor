"""Isolated cross-process approval verification. No upstream provider requests."""

import argparse
import asyncio
import json
import math
import os
from hashlib import sha256
from pathlib import Path

import httpx
from psycopg import connect, sql
from t07_check_report import check_report
from test_approval_lifecycle import DELIVERY_CONFIRMATION, DELIVERY_GOAL, delivery_plan
from test_graph import EMAIL, accepted, blocked, draft, finish, sub, tool, write
from test_writer_contract import LONG_EMAIL

from conductor.api.main import create_app
from conductor.config.settings import Settings
from conductor.db.tasks import Tasks
from conductor.llm.base import FakeLLM


async def phase(name, root, database, *, separate=False, modify=False):
    outbox = root / "workspace" / "outbox"
    arguments = LONG_EMAIL if separate else EMAIL
    effective = (
        {
            **arguments,
            "to": "approved@example.test",
            "body": "Owner replacement\n" + arguments["body"],
        }
        if separate or modify
        else arguments
    )
    decision = "modify" if separate or modify else "approve"
    delivery_step = "s2" if separate else "s1"
    occurrence = "2:1" if separate else "1:2"
    prior_email_events = ["error", "escalated"] if separate else ["escalated"]
    before = None
    if name in ("finish", "finish-before-record"):
        # Inspect from a fresh process before startup reconciliation can schedule a worker.
        key = (root / "task-id").read_text()
        with connect(
            database.set(drivername="postgresql").render_as_string(hide_password=False),
            options="-c default_transaction_read_only=on",
        ) as conn:
            (authorization,) = conn.execute(
                "SELECT id, subtask_id, proposed_action, payload FROM approvals WHERE task_id=%s "
                "AND level='approve_action' AND trigger='sensitive_tool' AND status='resolved' "
                "AND decision=%s AND resolved_at IS NOT NULL",
                (key, decision),
            ).fetchall()
            approval_id, subtask, proposal, payload = authorization
            assert subtask == delivery_step and proposal == {
                "tool": "send_email",
                "arguments": arguments,
                "occurrence": occurrence,
            }
            assert payload == (effective if decision == "modify" else None)
            saved_events = conn.execute(
                "SELECT status FROM trace_events WHERE task_id=%s AND type='tool_call' "
                "AND name='send_email' ORDER BY seq",
                (key,),
            ).fetchall()
            expected = prior_email_events + (["ok"] if name == "finish" else [])
            assert saved_events == [(status,) for status in expected]
        (artifact,) = outbox.iterdir()
        assert artifact.name == sha256(approval_id.encode()).hexdigest() + ".json"
        assert json.loads(artifact.read_bytes()) == effective
        before = artifact.stat()
        print(
            f"Before reconciliation: one authorized artifact, {expected.count('ok')} successful delivery records."
        )
    script = []
    if name == "pause":
        script = (
            [
                delivery_plan(qualified=True, successfully=True),
                write("Verified maintenance report."),
                tool("send_email", **EMAIL),
                finish(),
                accepted(),
                blocked(),
            ]
            if separate
            else [draft(sub(1, tools=["send_email"])), write("Verified offline incident report.")]
        )
        script.append(tool("send_email", **arguments))
    elif name in ("finish", "finish-before-record"):
        script = [
            finish(DELIVERY_CONFIRMATION, email_only=True) if separate else finish(),
            accepted(),
        ]
    if name == "damaged":
        script = [blocked(), blocked()]
    fake = FakeLLM(script)
    cfg = Settings(
        _env_file=None,
        cache_dir=root / "cache",
        tools_mode="fixture",
        eval_mode="live",
        llm_provider="gemini",
        gemini_model="gemini-3.5-flash-lite",
        gemini_api_key=None,
        groq_api_key=None,
        tavily_api_key=None,
    )
    app = create_app(
        memory_enabled=False,
        settings=cfg,
        database_url=database,
        workspace=root / "workspace",
        factory=lambda: fake,
    )
    if name in ("crash", "crash-before-record"):
        original = Tasks.record

        def after_publication(self, event):
            if (
                name == "crash-before-record"
                and event.name == "send_email"
                and event.status == "ok"
            ):
                os._exit(74)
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
                    json={
                        "goal": DELIVERY_GOAL
                        if separate
                        else "Prepare an offline incident report and simulate its delivery."
                    },
                )
                r.raise_for_status()
                key = r.json()["id"]
                (root / "task-id").write_text(key)
            else:
                key = (root / "task-id").read_text()
            await asyncio.gather(*runner.active)
            task = (await client.get("/tasks/" + key)).json()
            records = (await client.get("/approvals", params={"task_id": key})).json()
            (approval,) = [row for row in records if row["trigger"] == "sensitive_tool"]
            if name in ("pause", "resolve"):
                assert task["status"] == "awaiting_approval" and approval["status"] == "pending"
                assert not (root / "workspace" / "outbox").exists()
                if separate and name == "pause":
                    report = (root / "workspace" / key / "report.md").read_bytes()
                    (root / "report-digest").write_text(sha256(report).hexdigest())
                if decision == "modify":
                    print(
                        "Owner pause check:",
                        check_report(database, root / "workspace", "pause", key, approval["id"]),
                    )
                if not separate:
                    cp = await runner.saver.aget_tuple({"configurable": {"thread_id": key}})
                    outcome = cp.checkpoint["channel_values"]["outcomes"][delivery_step]
                    digest = sha256(
                        (root / "workspace" / key / "drafts/s1-1.md").read_bytes()
                    ).hexdigest()
                    assert outcome.report_hash == digest
                    assert outcome.continuation["occurrence"] == occurrence
                    assert not (root / "workspace" / key / "report.md").exists()
                if name == "resolve":
                    runner.fill = lambda: None  # Lose the volatile wakeup after SQL commits.
                    r = await client.post(
                        "/approvals/" + approval["id"],
                        json={
                            "decision": decision,
                            **({"payload": effective} if decision == "modify" else {}),
                        },
                    )
                    assert r.status_code == 200
                    assert (await client.get("/tasks/" + key)).json()["status"] == "queued"
            elif name == "damaged":
                assert approval["status"] == "resolved" and approval["decision"] == decision
                assert task["status"] == "awaiting_approval" and not list(outbox.glob("*.json"))
                assert [r["trigger"] for r in records if r["status"] == "pending"] == [
                    "repeated_subtask_failure"
                ]
                events = [e for e in runner.tasks.tool_events(key) if e.name == "send_email"]
                assert [e.status for e in events] == ["escalated", "error"]
                assert (
                    events[-1].output["error"] == "report_not_ready"
                    and not events[-1].meta["charged"]
                )
            elif name in ("finish", "finish-before-record"):
                assert task["status"] == "completed" and approval["decision"] == decision, task[
                    "error"
                ]
                if decision == "modify":
                    print(
                        "Owner completion check:",
                        check_report(database, root / "workspace", "complete", key, approval["id"]),
                    )
                (artifact,) = outbox.iterdir()
                if before is not None:
                    assert os.path.samestat(before, artifact.stat())
                    assert before.st_mtime_ns == artifact.stat().st_mtime_ns
                assert artifact.stem == sha256(approval["id"].encode()).hexdigest()
                assert json.loads(artifact.read_bytes()) == effective
                report = (root / "workspace" / key / "report.md").read_bytes()
                assert report.decode() == task["result"]
                assert "writer: v3" in task["result"]
                assert "reviewer: v3" in task["result"]
                turns = 9 if separate else 5
                assert task["totals"]["tokens_in"] == 10 * turns
                assert task["totals"]["tokens_out"] == 3 * turns
                assert math.isclose(task["totals"]["cost_usd"], 0.0000105 * turns)
                assert len(fake.requests) == 2
                events = runner.tasks.tool_events(key)
                deliveries = [e for e in events if e.name == "send_email"]
                assert [e.status for e in deliveries] == [*prior_email_events, "ok"]
                assert deliveries[-1].meta["approval_id"] == approval["id"]
                assert deliveries[-1].meta["subtask_id"] == approval["subtask_id"]
                assert deliveries[-1].output["path"] == "outbox/" + artifact.name
                assert all(e.prompt_version == "v3" for e in events)
                if separate:
                    assert deliveries[0].meta["subtask_id"] == "s1"
                    assert deliveries[0].output["error"] == "sensitive_action_out_of_scope"
                    assert "approval_id" not in deliveries[0].meta
                    thread = {"configurable": {"thread_id": key}}
                    checkpoint = await runner.saver.aget_tuple(thread)
                    state = checkpoint.checkpoint["channel_values"]
                    outcome = state["outcomes"][delivery_step]
                    (receipt,) = outcome.deliveries
                    assert receipt.arguments.model_dump() == effective
                    assert (
                        receipt.approval_id == approval["id"] and receipt.occurrence == occurrence
                    )
                    digest = (root / "report-digest").read_text()
                    assert outcome.delivery_report_hash == digest == sha256(report).hexdigest()
                    assert outcome.review.verdict == "accept"
                    assert [e.name for e in events].count("write_file") == 1
                    print(
                        f"Verified unchanged report {digest} and {10 * turns}/{3 * turns} tokens."
                    )
            else:
                raise AssertionError("Crash injection point was not reached")
            print(name, key, approval["id"], task["status"], "verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "phase",
        choices=(
            "damaged",
            "create",
            "pause",
            "resolve",
            "crash",
            "finish",
            "crash-before-record",
            "finish-before-record",
        ),
    )
    parser.add_argument("suffix", type=int)
    parser.add_argument("--separate-delivery", action="store_true")
    parser.add_argument("--modify", action="store_true")
    args = parser.parse_args()
    dbname = f"conductor_t06_verify_{args.suffix}"
    root = Path(".cache") / dbname
    local = Settings(_env_file=None).database_url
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
            runner.run(
                phase(
                    args.phase,
                    root,
                    local.set(database=dbname),
                    separate=args.separate_delivery,
                    modify=args.modify,
                )
            )
