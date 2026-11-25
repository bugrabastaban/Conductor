"""Read-only acceptance check for one owner-run canonical demo."""

import argparse
import hashlib
from pathlib import Path
from uuid import UUID

from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import Connection
from psycopg.rows import dict_row
from sqlalchemy import select
from sqlalchemy.orm import Session

from conductor.config.settings import Settings
from conductor.db.models import TaskRow, TraceEventRow
from conductor.db.session import make_engine
from conductor.graph.state import checkpoint_serializer
from conductor.tools.schemas import ToolFailure
from conductor.tools.workspace import Workspace

GOAL = (
    "Compare the three cloud plans described in the knowledge pages, compute the 12-month "
    "cost for a team of 5, write a one-page recommendation, and email it to team@example.com."
)


def verify(task, state, events, artifact):
    if task.goal != GOAL or task.status != "completed" or task.id != state["task_id"]:
        raise ValueError("Expected the completed canonical demo and its own checkpoint.")
    if state["totals"].cached_calls or state["totals"].tokens_in <= 0:
        raise ValueError("Inconclusive live run: use a fresh cache and verify measured LLM usage.")
    fault = next(
        (
            event
            for event in events
            if event.name == "web_search"
            and event.status == "error"
            and event.meta.get("fault_mode") == "error_once"
            and isinstance(event.output, dict)
            and event.output.get("error") == "injected_error"
        ),
        None,
    )
    if fault is None:
        raise ValueError("Inconclusive: this task did not trigger the injected web_search fault.")
    key = fault.meta["subtask_id"]
    accepted = state["outcomes"][key]
    if accepted.status != "done" or not accepted.review or accepted.review.verdict != "accept":
        raise ValueError("Research never reached an accepted outcome.")
    evidence = []
    for event in events:
        if (
            event.seq <= fault.seq
            or event.meta.get("subtask_id") != key
            or event.status != "ok"
            or not isinstance(event.output, dict)
        ):
            continue
        useful = (event.name == "web_search" and event.output.get("results")) or (
            event.name == "fetch_url" and (event.output.get("text") or event.output.get("preview"))
        )
        if useful and any(
            entry["tool"] == event.name
            and entry["output"] == event.output
            and entry["attempt"] == event.meta["attempt"]
            for entry in accepted.evidence
        ):
            evidence.append(event)
    if not evidence:
        raise ValueError(
            "Missing successful source evidence after the fault in the accepted research."
        )
    receipt = hashlib.sha256(artifact.encode()).hexdigest()
    if (
        not artifact.strip()
        or artifact != task.result
        or artifact != state["result"]
        or not any(
            item.status == "done"
            and item.review
            and item.review.verdict == "accept"
            and item.report_hash == receipt
            for item in state["outcomes"].values()
        )
    ):
        raise ValueError("The delivered report differs from the accepted artifact.")
    recovered = evidence[0]
    print(
        f"{task.id} {key}: injected web_search error at event {fault.seq}, attempt {fault.meta['attempt']}."
    )
    print(
        f"Accepted evidence from {recovered.name} at event {recovered.seq}, attempt {recovered.meta['attempt']}."
    )
    print(f"Completed report SHA-256 {receipt}.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("task_id", type=UUID)
    task_id = str(parser.parse_args().task_id)
    url = Settings().database_url
    engine = make_engine(url)
    try:
        with (
            Session(engine) as session,
            Connection.connect(
                url.set(drivername="postgresql").render_as_string(hide_password=False),
                autocommit=True,
                row_factory=dict_row,
            ) as conn,
        ):
            task = session.get(TaskRow, task_id)
            if task is None:
                raise ValueError(f"{task_id}: missing task.")
            if task.status != "completed":
                error = (
                    task.error
                    if task.error
                    in (
                        "execution_failed",
                        "timeout",
                        "invalid_plan",
                        "interrupted",
                        "approval_required",
                        "replay_cache_miss",
                        "subtask_blocked",
                        "review_failed",
                        "review_exhausted",
                        "report_unverified",
                        "blocked_dependencies",
                        "subtask_failed",
                    )
                    else "unspecified"
                )
                raise ValueError(
                    f"{task_id}: expected completed task (status={task.status}, error={error})."
                )
            checkpoint = PostgresSaver(conn, serde=checkpoint_serializer()).get_tuple(
                {"configurable": {"thread_id": task_id}}
            )
            if not checkpoint or checkpoint.checkpoint["channel_values"].get("task_id") != task_id:
                raise ValueError(f"{task_id}: missing matching checkpoint.")
            events = session.scalars(
                select(TraceEventRow)
                .where(TraceEventRow.task_id == task_id)
                .order_by(TraceEventRow.seq)
            ).all()
            try:
                artifact = Workspace(Path("workspace")).read(f"{task_id}/report.md", lambda: None)
            except ToolFailure as failure:
                if failure.result.error == "file_not_found":
                    raise ValueError(
                        f"{task_id}: completed task has no published report.md."
                    ) from None
                raise ValueError(f"{task_id}: cannot read the published report safely.") from None
            verify(task, checkpoint.checkpoint["channel_values"], events, artifact)
    except ValueError as error:
        raise SystemExit(str(error)) from None
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
