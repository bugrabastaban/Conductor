"""Evaluate a small, bounded subset of Python arithmetic without executing code."""

import ast
import math
import operator
from collections.abc import Callable

from conductor.tools.schemas import ToolFailure

Number = int | float
OPERATORS: dict[type[ast.operator], Callable[[Number, Number], object]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
}
MAX_BITS = 4_096


def _bounded(value: object) -> Number:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ToolFailure("invalid_expression", "Calculator requires real numbers.")
    if isinstance(value, int) and value.bit_length() > MAX_BITS:
        raise ToolFailure("arithmetic_limit", "Integer exceeds the calculator size limit.")
    if isinstance(value, float) and not math.isfinite(value):
        raise ToolFailure("arithmetic_limit", "Result is not finite.")
    return value


def _evaluate(node: ast.AST, depth: int) -> Number:
    if depth > 32:
        raise ToolFailure("arithmetic_limit", "Expression is nested too deeply.")
    if isinstance(node, ast.Constant):
        return _bounded(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        operand = _evaluate(node.operand, depth + 1)
        return operand if isinstance(node.op, ast.UAdd) else -operand
    if isinstance(node, ast.BinOp):
        operation = OPERATORS.get(type(node.op))
        if operation is not None or isinstance(node.op, ast.Pow):
            left = _evaluate(node.left, depth + 1)
            right = _evaluate(node.right, depth + 1)
            if operation is not None:
                return _bounded(operation(left, right))
            if abs(right) > 1_024 or (
                isinstance(left, int)
                and isinstance(right, int)
                and right > 0
                and (left.bit_length() - 1) * right >= MAX_BITS
            ):
                raise ToolFailure("arithmetic_limit", "Power exceeds the calculator size limit.")
            return _bounded(left**right)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
        function = node.func.id
        if function == "round" and len(node.args) in (1, 2):
            number = _evaluate(node.args[0], depth + 1)
            if len(node.args) == 1:
                return _bounded(round(number))
            digits = _evaluate(node.args[1], depth + 1)
            if not isinstance(digits, int) or abs(digits) > 1_024:
                raise ToolFailure("invalid_expression", "Round needs a bounded integer precision.")
            return _bounded(round(number, digits))
        if function in ("min", "max", "sum"):
            if len(node.args) == 1 and isinstance(node.args[0], (ast.Tuple, ast.List)):
                values = [_evaluate(item, depth + 1) for item in node.args[0].elts]
            elif function != "sum" and len(node.args) > 1:
                values = [_evaluate(item, depth + 1) for item in node.args]
            else:
                raise ToolFailure("invalid_expression", "Function needs numeric arguments.")
            if function == "sum":
                return _bounded(sum(values))
            if values:
                return min(values) if function == "min" else max(values)
    raise ToolFailure("invalid_expression", "Expression uses unsupported syntax.")


def calculate(expression: str) -> Number:
    if len(expression) > 2_000:
        raise ToolFailure("arithmetic_limit", "Expression exceeds the calculator size limit.")
    try:
        tree = ast.parse(expression.strip(), mode="eval")
        if sum(1 for _ in ast.walk(tree)) > 256:
            raise ToolFailure("arithmetic_limit", "Expression contains too many operations.")
        return _evaluate(tree.body, 0)
    except (SyntaxError, RecursionError):
        raise ToolFailure("invalid_expression", "Expression is invalid.") from None
    except ZeroDivisionError:
        raise ToolFailure("division_by_zero", "Cannot divide by zero.") from None
    except (OverflowError, ValueError):
        raise ToolFailure("arithmetic_limit", "Result exceeds the calculator size limit.") from None
