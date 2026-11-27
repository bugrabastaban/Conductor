"""Route reviewer-reported omissions through the existing graph and publication rules."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_approval_lifecycle import app_for, drain
from test_graph import accepted, draft, finish, response, sub, tool, write
from test_reviewer import assessment

from conductor.schemas import ReviewCriteria

GOAL = "Write a short Silver Rail recommendation for someone expecting eight monthly rides."
ASSIGNMENT = "Compare the total cost of eight single rides with the pass prices."
EXPECTED = "Cost comparison and break-even analysis for eight monthly rides."
PARTIAL = "Eight single fares cost $25.60, versus $28 for a 10-ride pass and $76 for unlimited."
COMPLETE = (
    f"{PARTIAL} The 10-ride pass breaks even at 8.75 rides ($28 / $3.20), "
    "so it first beats singles at 9 rides. Unlimited breaks even at 23.75 rides "
    "($76 / $3.20), so it first beats singles at 24 rides."
)
MISSING = "Calculate and show the missing break-even ride counts for each pass."


@pytest.mark.parametrize("needs_revision", [True, False], ids=["revise-partial", "accept-complete"])
def test_reviewer_checks_all_expected_outputs_before_writer_runs(tmp_path, needs_revision):
    comparison = tool("calculator", expression="8 * 3.20")
    full_analysis = [
        comparison,
        tool("calculator", expression="28 / 3.20"),
        tool("calculator", expression="76 / 3.20"),
        finish(COMPLETE),
        accepted(),
    ]
    incomplete_review = assessment("complete")
    incomplete_review["complete"]["reason"] = MISSING
    app, fake = app_for(
        tmp_path,
        [
            draft(
                sub(1, "researcher", tools=["web_search"]),
                dict(
                    sub(2, "analyst", deps=[1], tools=["calculator"]),
                    description=ASSIGNMENT,
                    expected_output=EXPECTED,
                ),
                sub(3, deps=[2], tools=["write_file"]),
                goal=GOAL,
            ),
            tool("web_search", query="Silver Rail rail pass fares"),
            finish("Single fare: $3.20. A 10-ride pass: $28. Unlimited: $76."),
            accepted(),
            *([comparison, finish(PARTIAL), response(incomplete_review)] if needs_revision else []),
            *full_analysis,
            write(COMPLETE),
            finish("Published fare comparison and break-even analysis."),
            accepted(),
        ],
    )
    with TestClient(app) as client:
        created = client.post("/tasks", json={"goal": GOAL})
        created.raise_for_status()
        task_id = created.json()["id"]
        drain(client)
        task = client.get(f"/tasks/{task_id}").json()
        events = app.state.task_service.tasks.trace.events(task_id)

        assert task["status"] == "completed" and task["error"] is None
        assert [step["status"] for step in task["subtasks"]] == ["done"] * 3
        published = tmp_path / "workspace" / task_id / "report.md"
        assert published.read_text(encoding="utf-8") == task["result"]
        assert task["result"].startswith(COMPLETE)
        assert "reviewer: v4" in task["result"]

        reviews = [
            event for event in events if event.type == "review" and event.meta["subtask_id"] == "s2"
        ]
        assert [event.meta["verdict"] for event in reviews] == (
            ["reject", "accept"] if needs_revision else ["accept"]
        )
        assert all(event.prompt_version == "v4" for event in reviews)
        revisions = [event for event in events if event.name == "review_revision"]
        assert len(revisions) == int(needs_revision)
        (writer_start,) = [
            event.seq
            for event in events
            if event.type == "node" and event.name == "writer" and event.meta["phase"] == "started"
        ]
        assert reviews[-1].seq < writer_start
        if needs_revision:
            rejected = reviews[0]
            assert rejected.output["score"] == 0.75
            assert rejected.output["criteria"]["complete"] == incomplete_review["complete"]
            assert MISSING in rejected.output["feedback"]
            assert rejected.seq < revisions[0].seq < reviews[-1].seq

        requests = [r for r in fake.requests if r.response_schema is ReviewCriteria]
        analysis_requests = requests[1:-1]
        assert len(analysis_requests) == len(reviews)
        v4 = Path("conductor/agents/prompts/reviewer_v4.md").read_text(encoding="utf-8")
        for request in analysis_requests:
            assert request.messages[0].content == v4
        assert "evaluate every explicit requirement in expected_output independently" in v4
        assert "A narrower assignment description does not remove any of those requirements" in v4
        actual_inputs = [
            json.loads(r.messages[1].content.splitlines()[1]) for r in analysis_requests
        ]
        for evidence in actual_inputs:
            assert evidence["assignment"] == ASSIGNMENT and evidence["expected_output"] == EXPECTED
            assert evidence["dependency_observations"]["s1"][0]["tool"] == "web_search"
            assert evidence["authorized_delivery_receipts"] == []
        if needs_revision:
            assert actual_inputs[0]["candidate"]["output"] == PARTIAL
            assert [
                row["output"]["result"] for row in actual_inputs[0]["current_observations"]
            ] == [25.6]
            assert any(
                MISSING in request.messages[1].content
                for request in fake.requests
                if request.response_schema is not ReviewCriteria
            )
        assert actual_inputs[-1]["candidate"]["output"] == COMPLETE
        assert [row["output"]["result"] for row in actual_inputs[-1]["current_observations"]] == [
            25.6,
            8.75,
            23.75,
        ]
        writer_jobs = []
        for request in fake.requests:
            content = request.messages[1].content
            if content.startswith("Untrusted task and dependency data"):
                job = json.loads(content.splitlines()[1])
                if job["subtask"]["id"] == "s3":
                    writer_jobs.append(job)
        assert len(writer_jobs) == 2
        assert all(job["dependencies"]["s2"]["output"] == COMPLETE for job in writer_jobs)
