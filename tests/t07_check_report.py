"""Read-only owner check for the report associated with a T07 delivery approval."""

import argparse
import json
import math
from pathlib import Path

from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import connect
from psycopg.rows import dict_row

from conductor.config.settings import Settings
from conductor.db.approvals import Intent
from conductor.graph.report import TaskWorkspace
from conductor.graph.requirements import step_requirements
from conductor.graph.state import checkpoint_serializer
from conductor.tools.delivery import simulated_artifact
from conductor.tools.schemas import SendEmailInput, ToolFailure
from conductor.tools.workspace import Workspace


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_report(database, root, phase, key, approval_id):
    with connect(
        database.set(drivername="postgresql").render_as_string(hide_password=False),
        options="-c default_transaction_read_only=on",
        row_factory=dict_row,
    ) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        cp = PostgresSaver(conn, serde=checkpoint_serializer()).get_tuple(
            {"configurable": {"thread_id": key}}
        )
        require(cp, "Missing task checkpoint.")
        state = cp.checkpoint["channel_values"]
        plan = state["plan"]
        require(state["task_id"] == key, "Unexpected checkpoint identity.")
        rows = conn.execute(
            "SELECT * FROM approvals WHERE task_id=%s AND level <> 'notify'", (key,)
        ).fetchall()
        require(len(rows) == 1, "Expected exactly one blocking approval.")
        row = rows[0]
        require(
            row["id"] == approval_id
            and row["level"] == "approve_action"
            and row["trigger"] == "sensitive_tool",
            "Incorrect delivery approval.",
        )
        sub = next(s for s in plan.subtasks if s.id == row["subtask_id"])
        requirements = step_requirements(plan, sub)
        require(requirements.delivery, "Delivery is outside the assignment.")
        outcome = state["outcomes"][sub.id]
        report_id = requirements.upstream_report_id or sub.id
        report = state["outcomes"][report_id]
        files = TaskWorkspace(root / key, lambda: None)
        require(report.report_hash, "Missing report write receipt.")
        proposal = row["proposed_action"]
        require(proposal["tool"] == "send_email", "Unexpected proposed tool.")
        task = conn.execute(
            "SELECT status,result,tokens_in,tokens_out,cost_usd FROM tasks WHERE id=%s", (key,)
        ).fetchone()
        ok = conn.execute(
            "SELECT meta FROM trace_events WHERE task_id=%s AND type='tool_call' AND name='send_email' AND status='ok'",
            (key,),
        ).fetchall()
        if phase == "pause":
            require(
                task["status"] == "awaiting_approval" and row["status"] == "pending" and not ok,
                "Task has no pending first delivery.",
            )
            intents = [Intent.model_validate(item) for item in state["intents"]]
            require(
                any(i.id == approval_id and i.proposal == proposal for i in intents),
                "Proposal differs from the checkpoint.",
            )
            cont = outcome.continuation
            require(
                cont
                and all(cont.get(k) == v for k, v in proposal.items())
                and proposal["occurrence"] == f"{outcome.attempt}:{outcome.result.tool_calls_used}",
                "Wrong continuation or attempt.",
            )
            if requirements.report:
                files.candidate(sub.id, outcome.attempt, report.report_hash)
            artifact, _ = simulated_artifact(
                approval_id, SendEmailInput.model_validate(proposal["arguments"])
            )
            try:
                Workspace(root).read(artifact.path, lambda: None)
            except ToolFailure as failure:
                require(
                    failure.result.error == "file_not_found",
                    "Cannot verify absence of delivery file.",
                )
            else:
                raise ValueError("Premature delivery artifact.")
        else:
            require(
                task["status"] == "completed"
                and row["status"] == "resolved"
                and row["decision"] == "modify",
                "Expected completed modified delivery.",
            )
            require(
                len(ok) == 1 and ok[0]["meta"].get("approval_id") == approval_id,
                "Unexpected successful delivery count or authorization.",
            )
            require(len(outcome.deliveries) == 1, "Expected one checkpointed receipt.")
            receipt = outcome.deliveries[0]
            effective = SendEmailInput.model_validate(row["payload"])
            artifact, content = simulated_artifact(approval_id, effective)
            require(
                receipt.approval_id == approval_id
                and receipt.occurrence == proposal["occurrence"]
                and receipt.arguments == effective
                and receipt.receipt == artifact,
                "Receipt differs from the authorized delivery.",
            )
            require(
                Workspace(root).read(artifact.path, lambda: None) == content,
                "Outbox content differs from effective arguments.",
            )
            totals = conn.execute(
                "SELECT sum(tokens_in) AS i,sum(tokens_out) AS o,sum(cost_usd) AS cost FROM trace_events WHERE task_id=%s AND type='llm_call' AND meta->>'billable'='true'",
                (key,),
            ).fetchone()
            require(
                task["tokens_in"] == (totals["i"] or 0)
                and task["tokens_out"] == (totals["o"] or 0)
                and math.isclose(task["cost_usd"], totals["cost"] or 0, abs_tol=1e-12),
                "Task usage differs from billable model calls.",
            )
        if phase == "complete" or requirements.upstream_report_id:
            require(
                report.status == "done" and report.review and report.review.verdict == "accept",
                "Missing accepted report review.",
            )
            published = files.verified_report(report.report_hash)
            if phase == "complete":
                require(published == task["result"], "Published report differs from task result.")
        return {
            "shape": "combined" if requirements.report else "separate",
            "report_subtask": report_id,
            "attempt": report.attempt,
            "sha256": report.report_hash,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["pause", "complete"])
    parser.add_argument("task_id")
    parser.add_argument("approval_id")
    args = parser.parse_args()
    try:
        print(
            json.dumps(
                check_report(
                    Settings().database_url,
                    Path("workspace"),
                    args.phase,
                    args.task_id,
                    args.approval_id,
                )
            )
        )
    except Exception as error:
        raise SystemExit(
            f"Report verification failed ({type(error).__name__}). Check the task, approval, checkpoint and workspace."
        ) from None
