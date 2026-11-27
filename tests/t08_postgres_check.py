"""Verify a T08 crash boundary using a disposable PostgreSQL database."""

import argparse
import asyncio
import os
from pathlib import Path

import httpx
from psycopg import connect, sql
from test_graph import draft, sub
from test_memory import GOAL, LESSON, NEXT, SCRIPT, extraction
from test_task_lifecycle import config

from conductor.api.main import create_app
from conductor.config.settings import Settings
from conductor.llm.base import FakeLLM
from conductor.memory.embedding import FakeEmbedding


async def phase(name, root, database):
    workspace = root / "workspace"
    fake = FakeLLM(
        [*SCRIPT, extraction(LESSON)]
        if name == "write-crash"
        else [draft(sub(1), goal=NEXT), *SCRIPT[1:], extraction()]
    )
    app = create_app(
        settings=config(root, env="dev", memory_dir=root / "memory"),
        database_url=database,
        workspace=workspace,
        factory=lambda: fake,
        embeddings=FakeEmbedding({GOAL: [1.0, 0.0], NEXT: [1.0, 0.0], LESSON: [1.0, 0.0]}),
    )
    async with app.router.lifespan_context(app):
        runner = app.state.task_service
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://fixture"
        ) as client:
            if name == "write-crash":

                def exit_after_publish(task_id, *args):
                    (item,) = runner.memory.store.list("offline-t08")
                    assert item.task_id == task_id and item.text == LESSON
                    assert runner.tasks.memory_work(task_id)[1] is not None
                    assert runner.tasks.get(task_id).status == "completed"
                    assert not any(
                        e.type == "memory_written" for e in runner.tasks.trace.events(task_id)
                    )
                    (root / "task-id").write_text(task_id, encoding="utf-8")
                    (root / "memory-id").write_text(item.id, encoding="utf-8")
                    os._exit(75)

                runner.tasks.finish_memory = exit_after_publish
                task = await client.post("/tasks", json={"goal": GOAL, "user_id": "offline-t08"})
                task.raise_for_status()
                await asyncio.gather(*runner.active)
                raise AssertionError("Crash boundary was not reached")
            key = (root / "task-id").read_text()
            first = (await client.get(f"/tasks/{key}")).json()
            (record,) = (await client.get("/memories", params={"user_id": "offline-t08"})).json()
            assert record["id"] == (root / "memory-id").read_text() and record["task_id"] == key
            assert first["status"] == "completed" and first["totals"]["tokens_in"] == 50
            assert first["totals"]["tokens_out"] == 15 and not fake.requests
            assert not runner.tasks.pending_memory()
            (event,) = [e for e in runner.tasks.trace.events(key) if e.type == "memory_written"]
            assert event.output["ids"] == [record["id"]]
            assert (workspace / key / "report.md").read_text() == first["result"]
            second = await client.post("/tasks", json={"goal": NEXT, "user_id": "offline-t08"})
            second.raise_for_status()
            await asyncio.gather(*runner.active)
            next_key = second.json()["id"]
            assert LESSON in fake.requests[0].messages[1].content
            assert (await client.get(f"/tasks/{next_key}")).json()["status"] == "completed"
            assert (await client.post("/admin/reset")).json() == {"ok": True}
            assert not (await client.get("/tasks")).json()
            assert not (await client.get("/memories")).json()
            assert not (await client.get("/approvals")).json()
            assert await runner.saver.aget_tuple({"configurable": {"thread_id": key}}) is None
            assert await runner.saver.aget_tuple({"configurable": {"thread_id": next_key}}) is None
            assert (workspace / key / "report.md").read_text() == first["result"]
            print(
                "Recovered one stable lesson and one trace result without another extraction call."
            )
            print("Second task used it. Disposable reset cleared SQL, checkpoints, and Chroma.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("create", "write-crash", "recover"))
    parser.add_argument("suffix", type=int)
    args = parser.parse_args()
    database = Settings(_env_file=None).database_url
    if database.host not in ("127.0.0.1", "localhost", "::1") or database.port == 5432:
        raise SystemExit("Use a separate loopback PostgreSQL server on a non-default port.")
    dbname = f"conductor_t08_verify_{args.suffix}"
    root = Path(".cache") / dbname
    if args.phase == "create":
        root.mkdir(parents=True, exist_ok=False)
        with connect(
            database.set(drivername="postgresql", database="postgres").render_as_string(
                hide_password=False
            ),
            autocommit=True,
            connect_timeout=5,
        ) as conn:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(dbname)))
            print("Created isolated database on PostgreSQL", conn.info.server_version)
        (root / "port").write_text(str(database.port), encoding="ascii")
    else:
        if (root / "port").read_text() != str(database.port):
            raise SystemExit("The scratch database belongs to another service port.")
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            runner.run(phase(args.phase, root, database.set(database=dbname)))
