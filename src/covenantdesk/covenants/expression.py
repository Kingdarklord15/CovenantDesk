"""A tiny, safe arithmetic language for covenant formulas.

Examples: ``net_debt / ebitda``, ``debt.incl_lease_liabilities / tnw``,
``(ebitda - capex) / debt_service``.

Parsed with Python's ``ast`` but only a whitelist of nodes is accepted: numbers, names (with
dots), + - * /, unary minus and brackets. Anything else (calls, attributes on numbers,
subscripts, comparisons) is rejected, so text coming from a document or a model can never run
code.

Division is checked: a zero or negative denominator makes the result *not meaningful*. A
negative EBITDA gives a negative Debt/EBITDA, which would pass a "≤ 3.5x" test while the issuer
is in serious trouble.
"""

from __future__ import annotations

import ast
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation


class ExpressionError(ValueError):
    pass


class NotMeaningful(ArithmeticError):
    """A denominator was zero or negative."""

    def __init__(self, denominator: str, value: Decimal) -> None:
        super().__init__(f"denominator {denominator} = {value}")
        self.denominator = denominator
        self.value = value


@dataclass(frozen=True)
class Num:
    value: Decimal


@dataclass(frozen=True)
class Term:
    name: str


@dataclass(frozen=True)
class Neg:
    operand: Expr


@dataclass(frozen=True)
class Bin:
    op: str
    left: Expr
    right: Expr


Expr = Num | Term | Neg | Bin

_OPS: dict[type[ast.operator], str] = {
    ast.Add: "+",
    ast.Sub: "-",
    ast.Mult: "*",
    ast.Div: "/",
}


def _dotted(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_dotted(node.value)}.{node.attr}"
    raise ExpressionError(f"not a name: {ast.dump(node)}")


def _convert(node: ast.expr) -> Expr:
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        try:
            return Num(Decimal(str(node.value)))
        except InvalidOperation as e:  # pragma: no cover - ast already validated the literal
            raise ExpressionError(str(e)) from e
    if isinstance(node, ast.Name | ast.Attribute):
        return Term(_dotted(node))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return Neg(_convert(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        return Bin(_OPS[type(node.op)], _convert(node.left), _convert(node.right))
    raise ExpressionError(f"not allowed in a covenant formula: {ast.unparse(node)!r}")


def parse(text: str) -> Expr:
    if not text.strip():
        raise ExpressionError("empty formula")
    try:
        tree = ast.parse(text.strip(), mode="eval")
    except SyntaxError as e:
        raise ExpressionError(f"can't parse {text!r}: {e.msg}") from e
    return _convert(tree.body)


def terms(expr: Expr) -> list[str]:
    """Term names in order of first appearance."""
    out: list[str] = []

    def walk(e: Expr) -> None:
        match e:
            case Term(name) if name not in out:
                out.append(name)
            case Neg(x):
                walk(x)
            case Bin(_, left, right):
                walk(left)
                walk(right)
            case _:
                pass

    walk(expr)
    return out


def render(expr: Expr) -> str:
    match expr:
        case Num(v):
            return str(v)
        case Term(name):
            return name
        case Neg(x):
            return f"-{render(x)}"
        case Bin(op, left, right):
            return f"({render(left)} {op} {render(right)})"
    raise AssertionError(expr)  # pragma: no cover


def evaluate(expr: Expr, resolve: Mapping[str, Decimal] | Callable[[str], Decimal]) -> Decimal:
    get = resolve.__getitem__ if isinstance(resolve, Mapping) else resolve

    def ev(e: Expr) -> Decimal:
        match e:
            case Num(v):
                return v
            case Term(name):
                return get(name)
            case Neg(x):
                return -ev(x)
            case Bin("+", left, right):
                return ev(left) + ev(right)
            case Bin("-", left, right):
                return ev(left) - ev(right)
            case Bin("*", left, right):
                return ev(left) * ev(right)
            case Bin("/", left, right):
                numerator, denominator = ev(left), ev(right)
                if denominator <= 0:
                    raise NotMeaningful(render(right), denominator)
                return numerator / denominator
        raise AssertionError(e)  # pragma: no cover

    return ev(expr)
