"""Derive deliverables from the validated assignment, independent of authorization."""

import re

from pydantic import BaseModel

from conductor.schemas import Plan, Specialist, Subtask
from conductor.tools.approval import plan_declares_tool


class StepRequirements(BaseModel):
    report: bool = False
    delivery: bool = False
    upstream_report_id: str | None = None


def delivery_recipient(
    subtask: Subtask, report_writer: Subtask, *, qualified: bool = True
) -> str | None:
    inputs = {part.strip() for part in subtask.inputs}
    if not (
        subtask.specialist == report_writer.specialist == Specialist.WRITER
        and subtask.depends_on == [report_writer.id]
        and {report_writer.id, "tool:send_email"} <= inputs
        and inputs <= {report_writer.id, "tool:send_email", "tool:read_file"}
    ):
        return None
    address = r"(?P<recipient>[\w.+-]+@[\w-]+(?:\.[\w-]+)+)"
    words = r"(?:(?!and\b|then\b|or\b)[\w-]+ )"
    assignment = re.fullmatch(
        r"email (?:the )?" + words + r"+to " + address + r"\.?",
        subtask.description,
        re.IGNORECASE,
    )
    qualifier = "(?:" + words + "+)?" if qualified else ""
    completion = r"(?:sent|prepared|delivered)(?: successfully)?"
    submitted = r"confirmation that the " + words + r"+email has been submitted for sending"
    confirmation = re.fullmatch(
        r"(?:email delivery confirmation|confirmation of (?:simulated )?email delivery|"
        r"confirmation that the " + qualifier + r"email"
        r"(?: (?:containing|with) " + words + r"*[\w-]+)?"
        r" (?:has been|was) " + completion + r"(?: to " + address + r")?|" + submitted + r")\.?",
        subtask.expected_output,
        re.IGNORECASE,
    )
    if assignment and confirmation:
        recipient = assignment.group("recipient")
        if confirmation.group("recipient") in (None, recipient):
            return recipient
    return None


def is_delivery_only(subtask: Subtask, report_writer: Subtask) -> bool:
    return delivery_recipient(subtask, report_writer) is not None


def step_requirements(plan: Plan, subtask: Subtask) -> StepRequirements:
    if subtask.specialist != Specialist.WRITER:
        return StepRequirements()
    # A validated sensitive declaration assigns delivery work to this Writer.
    # A separate exact-call approval and a successful tool receipt prove delivery.
    delivery = plan_declares_tool(plan, subtask.id, "send_email")
    if delivery and len(subtask.depends_on) == 1:
        upstream = next(step for step in plan.subtasks if step.id == subtask.depends_on[0])
        if is_delivery_only(subtask, upstream):
            return StepRequirements(delivery=True, upstream_report_id=upstream.id)
    successors = [step for step in plan.subtasks if subtask.id in step.depends_on]
    report = (
        delivery
        or not successors
        or plan_declares_tool(plan, subtask.id, "write_file")
        or any(is_delivery_only(step, subtask) for step in successors)
    )
    return StepRequirements(report=report, delivery=delivery)


if __name__ == "__main__":
    import base64
    import json
    import sys

    from conductor.agents.plan_validation import validate_plan

    request = json.loads(base64.b64decode(sys.stdin.read().strip(), validate=True))
    validation = validate_plan(json.dumps(request["plan"]))
    if validation.plan is None:
        raise SystemExit("Expected a validated plan.")
    plan = validation.plan
    step = next((step for step in plan.subtasks if step.id == request["subtask_id"]), None)
    if step is None:
        raise SystemExit("Approval does not identify a planned subtask.")
    requirements = step_requirements(plan, step)
    upstream = next(
        (step for step in plan.subtasks if step.id == requirements.upstream_report_id), None
    )
    recipient = delivery_recipient(step, upstream) if upstream else None
    if recipient is None:
        raise SystemExit("Approval is outside the expected split delivery assignment.")
    print(
        json.dumps({"upstream_report_id": requirements.upstream_report_id, "recipient": recipient})
    )
