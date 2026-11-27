"""Translate coordinator state into stable approval occurrences and apply trusted decisions."""

from collections.abc import Callable
from typing import cast

from pydantic import JsonValue

from conductor.agents import REVIEWER_REQUIREMENTS_VERSIONS
from conductor.db.approvals import Intent
from conductor.graph.report import TaskWorkspace
from conductor.graph.requirements import step_requirements
from conductor.graph.state import RETRYABLE_EXECUTION_ERRORS, Outcome, State, Usage
from conductor.schemas import Approval, ApprovalTrigger, Plan, SubtaskStatus
from conductor.tools.schemas import ToolFailure


def requests(state: State) -> list[dict[str, JsonValue]]:
    result = []
    for sub in state["plan"].subtasks:
        item = state["outcomes"].get(sub.id)
        if not item:
            continue
        trigger: ApprovalTrigger
        proposal: JsonValue
        occurrence = str(item.attempt)
        if item.continuation and not item.human_approval_id:
            trigger = ApprovalTrigger.SENSITIVE_TOOL
            proposal = {k: item.continuation[k] for k in ("tool", "arguments", "occurrence")}
            occurrence = str(item.continuation["occurrence"])
            reason = "The validated simulated email requires human authorization."
        elif item.status == "failed" and not item.human_approval_id:
            if item.error == "review_exhausted":
                trigger = ApprovalTrigger.LOW_REVIEW_SCORE
                proposal = item.result.output
                reason = item.feedback or "Review revisions exhausted."
            elif item.error in RETRYABLE_EXECUTION_ERRORS and sub.id not in state.get("grants", []):
                trigger = ApprovalTrigger.REPEATED_SUBTASK_FAILURE
                proposal = sub.description
                code = item.error or "subtask_failed"
                if "Requested report has no verified write." in item.warnings:
                    code = "report_write_missing"
                reason = f"Execution attempts exhausted ({code})."
            else:
                continue
        else:
            continue
        result.append(
            Intent(
                task_id=state["task_id"],
                subtask_id=sub.id,
                trigger=trigger,
                occurrence=occurrence,
                proposal=proposal,
                reasoning=reason,
            ).model_dump(mode="json")
        )
    return result


def apply_decisions(
    state: State, read: Callable[[str], Approval], workspace: TaskWorkspace
) -> State:
    history: dict[str, Outcome] = {}
    plan = state["plan"].model_copy(deep=True)
    grants = list(state.get("grants", []))
    ids = list(state.get("approvals", []))
    rejected = False
    for raw in state["intents"]:
        intent = Intent.model_validate(raw)
        record = read(intent.id)
        if record.id != intent.id:
            raise ValueError("Incorrect approval record")
        if (record.task_id, record.subtask_id, record.trigger, record.status) != (
            intent.task_id,
            intent.subtask_id,
            intent.trigger,
            "resolved",
        ) or record.decision is None:
            raise ValueError("Missing matching durable decision")
        ids.append(record.id)
        modify = record.decision == "modify"
        reject = record.decision == "reject"
        if intent.trigger == "low_plan_confidence":
            if modify:
                plan = Plan.model_validate(record.payload)
            rejected = reject
            continue
        key = intent.subtask_id
        assert key is not None
        sub = next(s for s in plan.subtasks if s.id == key)
        reviewer_version = state.get("reviewer_prompt_version")
        requirements = (
            step_requirements(plan, sub)
            if reviewer_version in REVIEWER_REQUIREMENTS_VERSIONS
            else None
        )
        item = state["outcomes"][key].model_copy(deep=True)
        item.usage = Usage()
        item.human_approval_id = record.id
        entry = f"{key}:{item.attempt}:human"
        if intent.trigger == "sensitive_tool":
            if reject:
                item.status = SubtaskStatus.SKIPPED
                item.continuation = None
                if item.report_hash or "tool:write_file" in sub.inputs:
                    item.error = "required_report_skipped"
                item.report_hash = None
                item.warnings.append("Human rejected the email. Email was not sent.")
            else:
                assert item.continuation
                item.continuation["effective"] = (
                    record.payload if modify else item.continuation["arguments"]
                )
                entry = f"{key}:{item.attempt}:{item.result.tool_calls_used}:permit"
        elif intent.trigger == "repeated_subtask_failure":
            if not reject:
                grants.append(key)
                if modify:
                    sub.description = cast(str, record.payload)
                item.status = SubtaskStatus.PENDING
                item.feedback = (
                    "Use the authorized additional attempt to complete the assigned work."
                )
                item.error = None
        elif not reject:
            item.error = None
            text = cast(str, record.payload if modify else record.proposed_action)
            try:
                requires_report = sub.specialist == "writer" and (
                    bool(item.report_hash)
                    or (
                        requirements.report
                        if requirements is not None
                        else "tool:write_file" in sub.inputs
                        or not any(key in s.depends_on for s in plan.subtasks)
                        and not item.delivery_report_hash
                    )
                )
                if item.delivery_report_hash:
                    workspace.verified_report(item.delivery_report_hash)
                if modify and requires_report:
                    with workspace.attempt(
                        key,
                        item.attempt,
                        human=True,
                        writer_version=state.get("writer_prompt_version", "v1"),
                        reviewer_version=reviewer_version,
                    ):
                        workspace.write("report.md", text, workspace.check)
                        item.report_hash = workspace.report_receipt
                if item.report_hash:
                    workspace.publish(key, item.attempt, item.report_hash, human=modify)
                elif requires_report:
                    raise ToolFailure("report_unverified", "Missing verified report.")
            except ToolFailure:
                item.error = "report_unverified"
            if item.error is None:
                item.result.output = text
                item.status = SubtaskStatus.DONE
                item.warnings.append(
                    "Human replaced rejected output."
                    if modify
                    else "Human accepted rejected output."
                )
        history[entry] = item
    return {
        "plan": plan,
        "history": history,
        "intents": [],
        "grants": grants,
        "approvals": ids,
        "rejected": rejected,
        "error": "plan_rejected" if rejected else None,
    }
