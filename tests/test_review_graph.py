import asyncio
import json

import pytest
from test_graph import EMAIL, Harness, accepted, draft, finish, response, sub, tool, write
from test_reviewer import assessment

from conductor.graph.report import TaskWorkspace
from conductor.graph.state import merge_results
from conductor.graph.workflow import summarize
from conductor.tools.schemas import ToolFailure


def rejected():
    return response(assessment("grounded"))


@pytest.mark.parametrize("allow_revision", [0, 1])
def test_report_revision_or_exhaustion(tmp_path, allow_revision):
    h = Harness(
        tmp_path,
        [draft(sub(1)), write("Unsupported"), finish(), write("Corrected"), finish()],
        reviews=[rejected(), accepted()],
        max_review_cycles=allow_revision,
    )
    state = asyncio.run(h.run())
    report = tmp_path / "task" / "report.md"
    if allow_revision:
        assert state["result"] == report.read_text() and "Corrected" in state["result"]
        assert "Unsupported" not in state["result"]
        assert "grounded" in h.fake.requests[3].messages[1].content
    else:
        assert (
            state["error"] == "review_exhausted" and not report.exists() and not state.get("result")
        )
    assert state["outcomes"]["s1"].review_cycles == allow_revision


@pytest.mark.parametrize("budget", [0, 1])
def test_failure_retry_exhaustion(tmp_path, budget):
    h = Harness(tmp_path, [draft(sub(1)), finish(), finish()], max_subtask_retries=budget)
    state = asyncio.run(h.run())
    assert state["error"] == "subtask_failed"
    outcome = state["outcomes"]["s1"]
    assert outcome.failures == outcome.attempt == budget + 1
    assert not h.reviewer.requests


def test_mixed_sequence_at_both_limits(tmp_path):
    h = Harness(
        tmp_path,
        [
            draft(sub(1, tools=["send_email"])),
            write("v1"),
            tool("send_email", **EMAIL),
            finish(),
            finish(),
            write("v3"),
            finish(),
            write("v4"),
            tool("send_email", **EMAIL),
            finish(),
        ],
        reviews=[rejected(), rejected(), accepted()],
    )
    state = asyncio.run(h.run())
    outcome = state["outcomes"]["s1"]
    assert state["error"] is None and "v4" in state["result"]
    assert (outcome.attempt, outcome.failures, outcome.review_cycles) == (4, 1, 2)
    assert len(state["history"]) == 7
    assert any(
        "different approach" in r.messages[1].content and "grounded" in r.messages[1].content
        for r in h.fake.requests
    )
    totals = state["totals"]
    count = len(h.fake.requests) + len(h.reviewer.requests)
    assert totals.tokens_in == 10 * count and totals.tokens_out == 3 * count
    assert (
        summarize({**state, "history": merge_results(state["history"], state["history"])})["totals"]
        == totals
    )
    events = [e for e in h.records.events_for("task") if e.name == "send_email"]
    assert [(e.status, e.meta["attempt"]) for e in events] == [("escalated", 1), ("error", 4)]
    assert not list(tmp_path.rglob("outbox"))


@pytest.mark.parametrize(
    "bad", [response({"score": 1, "verdict": "accept"}), RuntimeError("provider unavailable")]
)
def test_no_implicit_acceptance(tmp_path, bad):
    h = Harness(tmp_path, [draft(sub(1)), write(), finish()], reviews=[bad])
    state = asyncio.run(h.run())
    assert state["error"] == "review_failed" and state["outcomes"]["s1"].status == "failed"
    assert not (tmp_path / "task" / "report.md").exists()


@pytest.mark.parametrize(
    "path", ["drafts/s1-1.md", "DRAFTS/x", "./report.md", "REPORT.MD", "drafts\\x", "DRAFTS~1/x"]
)
def test_model_paths_cannot_modify_private_or_published_artifacts(tmp_path, path):
    ws = TaskWorkspace(tmp_path / "ws", lambda: None)
    with ws.attempt("s1", 1), pytest.raises(ToolFailure):
        ws.write(path, "Rejected content", lambda: None)


def test_accepted_partial_survives_later_rejection(tmp_path):
    h = Harness(
        tmp_path,
        [
            draft(sub(1), sub(2, deps=[1])),
            write("Accepted partial"),
            finish(),
            write("Rejected terminal"),
            finish(),
        ],
        reviews=[accepted(), rejected()],
        max_review_cycles=0,
    )
    state = asyncio.run(h.run())
    assert state["error"] == "review_exhausted"
    assert "Accepted partial" in state["result"] and "Rejected terminal" not in state["result"]


@pytest.mark.parametrize(
    "mode,first,second",
    [
        ("error_once", "injected_error", None),
        ("error_always", "injected_error", "injected_error"),
        ("timeout_once", "timeout", None),
        ("empty_result", None, None),
    ],
)
def test_fixture_fault_is_task_local_and_observed(tmp_path, mode, first, second):
    steps = [
        draft(sub(1, "researcher"), sub(2, deps=[1])),
        tool("web_search", query="cloud plans"),
        tool("web_search", query="cloud plans"),
        finish("Observed results"),
        write(),
        finish(),
    ]
    h = Harness(tmp_path, steps, fault_injection={"tool": "web_search", "mode": mode})

    async def run():
        for key in ("task-a", "task-b"):
            state = await h.run(key)
            assert not state["error"]
            events = [e.output for e in h.records.events_for(key) if e.name == "web_search"]
            assert [e.get("error") for e in events] == [first, second]
            if mode == "empty_result":
                assert events == [{"results": []}, {"results": []}]
            elif mode != "error_always":
                assert events[1]["results"]

    asyncio.run(run())


def test_replaced_draft_cannot_receive_review_or_publication(tmp_path):
    h = Harness(tmp_path, [draft(sub(1)), write(), finish()])

    def change_draft(state):
        item = state.get("outcomes", {}).get("s1")
        if item and item.status == "in_review":
            (tmp_path / "task" / "drafts" / "s1-1.md").write_text("replacement")

    h.persist = change_draft
    state = asyncio.run(h.run())
    assert state["error"] == "report_unverified" and not h.reviewer.requests
    assert not (tmp_path / "task" / "report.md").exists()


def test_review_precedes_dependency_dispatch(tmp_path):
    h = Harness(
        tmp_path,
        [
            draft(sub(1, "researcher"), sub(2, deps=[1])),
            finish("draft"),
            finish("revised"),
            write(),
            finish(),
        ],
        reviews=[rejected(), accepted(), accepted()],
    )
    state = asyncio.run(h.run())
    assert not state["error"]
    writer = json.loads(h.fake.requests[-1].messages[1].content.split("\n", 1)[1])
    assert writer["dependencies"]["s1"]["output"] == "revised"
