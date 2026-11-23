"""Validate task plans and derive an execution order without calling an LLM."""

from collections.abc import Collection
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter

from pydantic import ValidationError

from conductor.config.defaults import MAX_SUBTASKS
from conductor.llm.base import SchemaIssue, StructuredOutputError
from conductor.schemas import Plan, Specialist, Subtask
from conductor.tools.catalog import builtin_tools

_FIELDS = Plan.model_fields.keys() | Subtask.model_fields.keys()
_SHAPE_HINTS = {
    "missing": "is required",
    "extra_forbidden": "contains an unsupported field",
    "json_invalid": "must be valid JSON",
    "incomplete_response": "must be a complete structured response",
    "model_type": "must be an object",
    "string_type": "must be a string",
    "string_too_short": "must contain non-whitespace text",
    "string_pattern_mismatch": "must be a subtask ID such as s1",
    "list_type": "must be a JSON array",
    "too_short": "must contain at least one subtask",
    "too_long": "must contain at most eight subtasks",
    "float_type": "must be a number from 0 to 1",
    "finite_number": "must be a finite number from 0 to 1",
    "greater_than_equal": "must be between 0 and 1",
    "less_than_equal": "must be between 0 and 1",
    "enum": "must be researcher, analyst, or writer",
    "literal_error": "must be low, medium, or high",
}


def schema_feedback(issues: tuple[SchemaIssue, ...]) -> tuple[str, ...]:
    feedback = []
    for issue in issues[:32]:
        location = issue.location[:-1] if issue.code == "extra_forbidden" else issue.location
        path = "plan"
        for part in location:
            if isinstance(part, int):
                path += f"[{part}]"
            elif part in _FIELDS:
                path += f".{part}"
        hint = _SHAPE_HINTS.get(issue.code, "must match the plan schema")
        feedback.append(f"{path} {hint}.")
    if len(issues) > 32:
        feedback.append("Check the remaining fields against the plan schema.")
    return tuple(dict.fromkeys(feedback))


@dataclass(frozen=True)
class PlanValidation:
    plan: Plan | None
    errors: tuple[str, ...] = ()

    @property
    def valid(self) -> bool:
        return self.plan is not None


def ready_subtasks(plan: Plan, completed: Collection[str]) -> tuple[Subtask, ...]:
    """Return unfinished subtasks whose dependencies are done, in declaration order."""
    done = set(completed)
    return tuple(
        subtask
        for subtask in plan.subtasks
        if subtask.id not in done and done.issuperset(subtask.depends_on)
    )


def _reference_errors(plan: Plan) -> list[str]:
    ids = {subtask.id for subtask in plan.subtasks}
    seen: set[str] = set()
    errors = []
    for index, subtask in enumerate(plan.subtasks):
        if subtask.id in seen:
            errors.append(f"subtasks[{index}].id repeats {subtask.id}. Assign a unique ID.")
        seen.add(subtask.id)
        for dependency in dict.fromkeys(subtask.depends_on):
            if dependency == subtask.id:
                errors.append(f"{subtask.id} depends on itself. Remove the self-dependency.")
            elif dependency not in ids:
                errors.append(f"{subtask.id} depends on unknown {dependency}. Use an existing ID.")
    return errors


def _topological_order(plan: Plan) -> tuple[Subtask, ...]:
    nodes = {subtask.id: subtask for subtask in plan.subtasks}
    positions = {subtask_id: index for index, subtask_id in enumerate(nodes)}
    sorter = TopologicalSorter({subtask_id: node.depends_on for subtask_id, node in nodes.items()})
    sorter.prepare()
    ordered: list[Subtask] = []
    while sorter.is_active():
        ready = sorted(sorter.get_ready(), key=positions.__getitem__)
        ordered.extend(nodes[subtask_id] for subtask_id in ready)
        sorter.done(*ready)
    return tuple(ordered)


def topological_order(plan: Plan) -> tuple[Subtask, ...]:
    """Return topological order, using declaration order to break ties."""
    if errors := _reference_errors(plan):
        raise ValueError(errors[0])
    return _topological_order(plan)


def _graph_errors(plan: Plan) -> list[str]:
    errors = []
    try:
        _topological_order(plan)
    except CycleError as error:
        cycle = " -> ".join(error.args[1])
        errors.append(f"Dependency cycle detected ({cycle}). Remove an edge from this cycle.")

    referenced = {dependency for subtask in plan.subtasks for dependency in subtask.depends_on}
    terminals = [subtask for subtask in plan.subtasks if subtask.id not in referenced]
    if len(terminals) != 1:
        found = ", ".join(subtask.id for subtask in terminals) or "none"
        errors.append(
            f"Expected exactly one terminal writer. Terminal subtasks found were {found}."
        )
    elif terminals[0].specialist != Specialist.WRITER:
        errors.append(f"Terminal subtask {terminals[0].id} must be assigned to writer.")

    dependencies = {subtask.id: list(subtask.depends_on) for subtask in plan.subtasks}
    if len(terminals) == 1:
        start = terminals[0].id
    else:
        start = plan.subtasks[0].id
        # For multiple terminal candidates, identify disconnected components separately.
        for subtask in plan.subtasks:
            for dependency in subtask.depends_on:
                dependencies[dependency].append(subtask.id)
    visited: set[str] = set()
    pending = [start]
    while pending:
        subtask_id = pending.pop()
        if subtask_id not in visited:
            visited.add(subtask_id)
            pending.extend(dependencies[subtask_id])
    detached = [subtask.id for subtask in plan.subtasks if subtask.id not in visited]
    if detached:
        errors.append(
            f"Subtasks {', '.join(detached)} are disconnected. Connect every subtask to the terminal writer."
        )
    return errors


def _tool_errors(plan: Plan) -> list[str]:
    tools = {tool.name: tool.allowed_specialists for tool in builtin_tools()}
    errors = []
    for subtask in plan.subtasks:
        for index, entry in enumerate(subtask.inputs):
            declaration = entry.strip()
            if not declaration.startswith("tool:"):
                continue
            name = declaration.removeprefix("tool:")
            allowed = tools.get(name)
            if allowed is None:
                names = ", ".join(f"tool:{tool}" for tool in sorted(tools))
                errors.append(
                    f"{subtask.id}.inputs[{index}] declares an unknown tool. Allowed declarations are {names}."
                )
            elif subtask.specialist not in allowed:
                specialists = ", ".join(sorted(allowed))
                errors.append(
                    f"{subtask.id} declares {declaration}. Assign this work to {specialists}."
                )
    return errors


def validate_plan(candidate: Plan | str, *, max_subtasks: int = MAX_SUBTASKS) -> PlanValidation:
    """Validate the public schema and then check graph and tool declaration rules."""
    try:
        raw = candidate.model_dump_json() if isinstance(candidate, Plan) else candidate
        plan = Plan.model_validate_json(raw, strict=True)
    except ValidationError as error:
        return PlanValidation(
            None, schema_feedback(StructuredOutputError.from_validation_error(error).issues)
        )

    limit = min(max_subtasks, MAX_SUBTASKS)
    errors = []
    if len(plan.subtasks) > limit:
        errors.append(
            f"Plan exceeds the configured subtask limit of {limit}. Combine related work."
        )
    references = _reference_errors(plan)
    errors.extend(references)
    if not references:
        errors.extend(_graph_errors(plan))
    errors.extend(_tool_errors(plan))
    if errors:
        return PlanValidation(None, tuple(errors))
    return PlanValidation(plan)
