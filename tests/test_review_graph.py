import asyncio
import json
from hashlib import sha256

import pytest
from test_graph import EMAIL, Harness, accepted, blocked, draft, finish, response, sub, tool, write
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
    assert state["error"] == "report_write_missing"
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
    first = state["intents"][0]
    state = asyncio.run(h.decide(state, "approve"))
    second = state["intents"][0]
    assert first["occurrence"] != second["occurrence"]
    state = asyncio.run(h.decide(state, "approve"))
    outcome = state["outcomes"]["s1"]
    assert state["error"] is None and "v4" in state["result"]
    assert (outcome.attempt, outcome.failures, outcome.review_cycles) == (4, 1, 2)
    assert len(state["history"]) == 11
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
    assert [(e.status, e.meta["attempt"]) for e in events] == [
        ("escalated", 1),
        ("ok", 1),
        ("escalated", 4),
        ("ok", 4),
    ]
    assert len(list((tmp_path / "outbox").glob("*.json"))) == 2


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
    state = asyncio.run(h.decide(state, "reject"))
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


@pytest.mark.parametrize("missing", [False, True])
def test_changed_draft_cannot_receive_review_or_publication(tmp_path, missing):
    h = Harness(tmp_path, [draft(sub(1)), write(), finish()])

    def change_draft(state):
        item = state.get("outcomes", {}).get("s1")
        if item and item.status == "in_review":
            path = tmp_path / "task" / "drafts" / "s1-1.md"
            if missing:
                path.unlink()
            else:
                path.write_text("replacement")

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


def test_missing_sources_are_blocked_and_never_unlock_dependents(tmp_path):
    research = sub(1, "analyst", tools=["read_file"])
    research["expected_output"] = "Documented source prices for each product."
    h = Harness(
        tmp_path,
        [
            draft(research, sub(2, "analyst", [1], ["calculator"]), sub(3, deps=[1, 2])),
            tool("read_file", path="knowledge/prices.md"),
            tool("read_file", path="prices.md"),
            blocked("Product pricing", "Unable to read either file; no pricing was available."),
            tool("read_file", path="reference/prices.md"),
            blocked("Product pricing", "The alternative file was also unavailable."),
        ],
    )
    state = asyncio.run(h.run())
    assert state["error"] == "subtask_blocked"
    assert set(state["history"]) == {"s1:1:work", "s1:2:work"}
    assert state["history"]["s1:1:work"].status == "pending"
    outcome = state["outcomes"]["s1"]
    assert outcome.status == "failed" and outcome.failures == outcome.attempt == 2
    assert outcome.result.notes == "Product pricing"
    assert outcome.result.output == "The alternative file was also unavailable."
    assert state["totals"].tokens_in == 60
    assert all(e.output["error"] == "file_not_found" for e in h.records.events_for("task"))
    assert not h.reviewer.requests and not state.get("result")
    assert not (tmp_path / "task" / "report.md").exists()


@pytest.mark.parametrize("fault", ["error_once", "error_always"])
def test_researcher_retries_read_only_lookup_across_attempts(tmp_path, fault):
    goal = "Find the ten-ride rail pass fare and write a sourced summary."
    query = "rail pass fares"
    source = "https://knowledge.example/transit/rail-passes"
    summary = f"The ten-ride pass costs USD 28. Source: {source}"
    search = tool("web_search", query=query)
    missing = blocked("Published fare", "Search failed before returning any fare data.")
    plan = draft(sub(1, "researcher", tools=["web_search"]), sub(2, deps=[1]), goal=goal)
    researched = response(
        {"decision": {"output": summary, "sources": [source], "notes": "", "email_only": False}}
    )
    steps = [plan, search, missing, search]
    steps.extend([researched, write(summary), finish()] if fault == "error_once" else [missing])
    h = Harness(tmp_path, steps, fault_injection={"tool": "web_search", "mode": fault})
    state = asyncio.run(h.run(goal=goal))

    retry = h.fake.requests[3]
    instruction, context = retry.messages
    assert instruction.role == "system"
    for phrase in (
        "single retryable tool error",
        "including in a new specialist attempt",
        "retry the same safe, read-only lookup once or use another supported source before returning Blocked",
        "valid response to a “different approach” hint",
        "tool-call limits, retry budgets, rate limits, and task deadline",
    ):
        assert phrase in instruction.content
    job = json.loads(context.content.split("\n", 1)[1])
    assert (job["attempt"], job["failures"], job["feedback"]) == (
        2,
        1,
        "Try a different approach using the observed errors.",
    )
    (prior,) = job["prior_evidence"]
    assert prior["input"] == {"query": query}
    assert prior["output"]["retryable"] is True and prior["output"]["error"] == "injected_error"
    searches = [e for e in h.records.events_for("task") if e.name == "web_search"]
    assert [(e.meta["attempt"], e.input, e.prompt_version) for e in searches] == [
        (1, {"query": query}, "v2"),
        (2, {"query": query}, "v2"),
    ]
    assert searches[0].output == prior["output"] and searches[0].status == "error"
    assert state["history"]["s1:1:work"].error == "subtask_blocked"
    research = state["outcomes"]["s1"]
    report = tmp_path / "task" / "report.md"
    if fault == "error_always":
        assert searches[1].output == prior["output"]
        assert state["error"] == "subtask_blocked" and research.failures == research.attempt == 2
        assert set(state["history"]) == {"s1:1:work", "s1:2:work"}
        assert not h.reviewer.requests and not report.exists() and not state.get("result")
        return

    assert searches[0].meta["fault_mode"] == "error_once" and searches[1].status == "ok"
    (hit,) = searches[1].output["results"]
    assert hit["url"] == source and "USD 28" in hit["snippet"]
    assert [(entry["attempt"], entry["output"]) for entry in research.evidence] == [
        (1, searches[0].output),
        (2, searches[1].output),
    ]
    assert research.status == "done" and research.review.verdict == "accept"
    writer = state["outcomes"]["s2"]
    assert state["error"] is None and writer.status == "done" and writer.review.verdict == "accept"
    published = report.read_text(encoding="utf-8")
    assert published == state["result"] and summary in published
    assert sha256(published.encode()).hexdigest() == writer.report_hash


def test_truthful_legacy_finish_without_calculation_fails_review(tmp_path):
    analysis = sub(1, "analyst", tools=["calculator"])
    analysis["expected_output"] = "A table with all annual costs."
    h = Harness(
        tmp_path,
        [
            draft(analysis, sub(2, deps=[1], tools=["send_email"])),
            finish("Unable to calculate annual costs because no pricing was available."),
        ],
        reviews=[response(assessment("complete"))],
        max_review_cycles=0,
    )
    state = asyncio.run(h.run())
    assert state["error"] == "review_exhausted"
    assert state["outcomes"]["s1"].review.score == 0.75
    assert state["outcomes"]["s1"].review.verdict == "reject"
    assert "s2" not in state["outcomes"] and not state.get("result")
    reviewer_request = h.reviewer.requests[0]
    assert "deferred email" not in reviewer_request.messages[0].content
    review_input = json.loads(reviewer_request.messages[1].content.split("\n")[1])
    assert review_input["expected_output"] == analysis["expected_output"]
    assert "goal" not in review_input


def test_blocked_writer_cannot_publish_a_successfully_written_draft(tmp_path):
    h = Harness(
        tmp_path,
        [draft(sub(1)), write("Unable to make a recommendation."), blocked()],
        max_subtask_retries=0,
    )
    state = asyncio.run(h.run())
    assert state["error"] == "subtask_blocked"
    assert state["outcomes"]["s1"].report_hash is None
    assert not h.reviewer.requests and not state.get("result")
    assert (tmp_path / "task" / "drafts" / "s1-1.md").is_file()
    assert not (tmp_path / "task" / "report.md").exists()


@pytest.mark.parametrize(
    "failed_call,error",
    [
        (tool("read_file", path="missing.md"), "file_not_found"),
        (
            response({"decision": {"name": "send_email", "arguments_json": json.dumps(EMAIL)}}),
            "forbidden_tool",
        ),
    ],
)
def test_tool_error_can_recover_inside_an_attempt(tmp_path, failed_call, error):
    h = Harness(
        tmp_path,
        [
            draft(sub(1, "analyst"), sub(2, deps=[1])),
            failed_call,
            tool("calculator", expression="12*5"),
            finish("Twelve units at five each cost sixty."),
            write(),
            finish(),
        ],
    )
    state = asyncio.run(h.run())
    assert state["error"] is None and state["result"]
    outcome = state["outcomes"]["s1"]
    assert outcome.status == "done" and outcome.failures == 0 and outcome.attempt == 1
    first, second, *_ = h.records.events_for("task")
    assert first.status == "error" and first.output["error"] == error
    assert second.status == "ok"


@pytest.mark.parametrize(
    "calls,email_status,warning",
    [
        ([], [], "declared but not attempted"),
        (
            [response({"decision": {"name": "send_email", "arguments_json": "{bad"}})],
            ["error"],
            "rejected before approval: invalid arguments",
        ),
        ([tool("send_email", **EMAIL)], ["escalated"], "approval is required"),
    ],
)
def test_email_warnings_follow_executor_observations(tmp_path, calls, email_status, warning):
    h = Harness(
        tmp_path,
        [draft(sub(1, tools=["send_email"])), write(), *calls, finish()],
        max_subtask_retries=0,
    )
    state = asyncio.run(h.run())
    if email_status == ["escalated"]:
        assert state["intents"][0]["trigger"] == "sensitive_tool"
        assert not h.reviewer.requests and not list(tmp_path.rglob("outbox"))
        assert [
            e.status for e in h.records.events_for("task") if e.name == "send_email"
        ] == email_status
        return
    assert state["error"] == "delivery_unverified"
    assert state["intents"][0]["trigger"] == "repeated_subtask_failure"
    assert len(state["warnings"]) == 1 and warning in state["warnings"][0]
    events = h.records.events_for("task")
    assert [event.status for event in events if event.name == "send_email"] == email_status
    assert not h.reviewer.requests and not state.get("result")
    assert not list(tmp_path.rglob("outbox"))
