"""HTTP workflow checks using the existing in-process API and fixture tools."""

import asyncio
import json

from fastapi.testclient import TestClient
from test_approval_lifecycle import drain, pending
from test_graph import (
    EMAIL,
    REPORT,
    accepted,
    demo_analysis,
    demo_research,
    draft,
    finish,
    sub,
    tool,
    write,
)
from test_t07_trace import app_for, flatten


def test_showcase_recovers_search_and_publishes_after_approval(tmp_path):
    goal = (
        "Compare the three cloud plans described in the knowledge pages, compute the 12-month "
        "cost for a team of 5, write a one-page recommendation, and email it to team@example.com."
    )
    research = demo_research()
    summary = REPORT + "\nAnnual totals: Boreal $810, Harbor $960, Summit $1260."
    app, _ = app_for(
        tmp_path,
        [
            draft(
                sub(1, "researcher", tools=["web_search", "fetch_url"]),
                sub(2, "analyst", [1], ["calculator"]),
                sub(3, deps=[2], tools=["write_file", "send_email"]),
                goal=goal,
            ),
            research[0],  # This first lookup consumes the one injected failure.
            *research,
            accepted(),
            *demo_analysis(),
            accepted(),
            write(summary),
            tool("send_email", **EMAIL),
            finish(),
            accepted(),
        ],
        fault_injection={"tool": "web_search", "mode": "error_once"},
    )
    with TestClient(app) as client:
        created = client.post("/tasks", json={"goal": goal})
        assert created.status_code == 201
        key = created.json()["id"]
        drain(client)
        assert client.get(f"/tasks/{key}").json()["status"] == "awaiting_approval"
        (approval,) = pending(client, key)
        assert approval["trigger"] == "sensitive_tool" and approval["subtask_id"] == "s3"
        outbox = tmp_path / "workspace" / "outbox"
        assert not list(outbox.glob("*.json"))
        client.post("/approvals/" + approval["id"], json={"decision": "approve"}).raise_for_status()
        drain(client)
        task = client.get(f"/tasks/{key}").json()
        trace = client.get(f"/tasks/{key}/trace").json()
        (resolved,) = client.get("/approvals", params={"task_id": key}).json()
        assert (resolved["id"], resolved["status"]) == (approval["id"], "resolved")
    events = sorted(flatten(trace["roots"]), key=lambda event: event["seq"])
    failure, recovery = [e for e in events if e["name"] == "web_search"]
    assert (failure["status"], failure["output"]["error"]) == ("error", "injected_error")
    assert recovery["status"] == "ok" and recovery["input"] == failure["input"]
    hits = {hit["url"] for hit in recovery["output"]["results"]}
    pages = [e for e in events if e["name"] == "fetch_url"]
    assert len(pages) == 3 and all(e["status"] == "ok" for e in pages)
    assert {e["input"]["url"] for e in pages} == hits
    assert [e["output"]["result"] for e in events if e["name"] == "calculator"] == [810, 960, 1260]
    gated, delivered = [e for e in events if e["name"] == "send_email"]
    assert (gated["status"], delivered["status"]) == ("escalated", "ok")
    assert delivered["meta"]["approval_id"] == approval["id"]
    (artifact,) = outbox.glob("*.json")
    assert json.loads(artifact.read_bytes()) == EMAIL
    assert task["status"] == "completed" and [s["status"] for s in task["subtasks"]] == ["done"] * 3
    assert summary in task["result"]
    assert (tmp_path / "workspace" / key / "report.md").read_text() == task["result"]


def test_task_capacity_queues_then_dispatches_an_isolated_second_task(tmp_path):
    goals = ["Publish the rail fare summary.", "Publish the ferry fare summary."]
    reports = ["Rail fare report", "Ferry fare report"]
    steps = [
        turn
        for goal, report in zip(goals, reports, strict=True)
        for turn in (draft(sub(1), goal=goal), write(report), finish(), accepted())
    ]
    app, fake = app_for(tmp_path, steps, max_concurrent_tasks=1)
    entered, release = asyncio.Event(), asyncio.Event()
    generate = fake.generate

    async def hold_first_plan(request):
        if not entered.is_set():
            entered.set()
            await release.wait()
        return await generate(request)

    fake.generate = hold_first_plan
    with TestClient(app) as client:
        first = client.post("/tasks", json={"goal": goals[0]}).json()["id"]
        try:
            client.portal.call(asyncio.wait_for, entered.wait(), 10)
            second = client.post("/tasks", json={"goal": goals[1]}).json()["id"]
            assert client.get(f"/tasks/{first}").json()["status"] == "planning"
            queued = client.get("/tasks", params={"status": "queued"}).json()
            assert [t["id"] for t in queued] == [second]
            assert not (tmp_path / "workspace" / second / "report.md").exists()
        finally:
            client.portal.call(release.set)
        drain(client)
        for key, report in zip((first, second), reports, strict=True):
            task = client.get(f"/tasks/{key}").json()
            assert task["status"] == "completed" and task["result"].startswith(report)
            assert (tmp_path / "workspace" / key / "report.md").read_text() == task["result"]
