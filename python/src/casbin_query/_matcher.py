from __future__ import annotations

import ast
import operator
import re
from collections.abc import Callable, Iterable
from functools import lru_cache
from itertools import pairwise
from typing import Any

from casbin import util

from ._evaluate import ORDERINGS, read_attribute
from ._expression import And, Condition, Expression, Or, all_of, any_of, negate
from ._roles import require_exact_names, rows_with_role
from ._row import RowValue
from .errors import UnsupportedPolicyError

_SYMBOLS: dict[type[ast.cmpop], str] = {
    ast.Eq: "==",
    ast.NotEq: "!=",
    ast.Lt: "<",
    ast.LtE: "<=",
    ast.Gt: ">",
    ast.GtE: ">=",
    ast.In: "in",
    ast.NotIn: "not in",
}
_POSITIVE = {"!=": "==", "not in": "in"}
_SEEN_FROM_THE_RIGHT = {
    "==": "==",
    "<": ">",
    "<=": ">=",
    ">": "<",
    ">=": "<=",
    "in": "contains",
}
_KNOWN_COMPARISONS: dict[str, Callable[[Any, Any], Any]] = {
    **ORDERINGS,
    "==": operator.eq,
    "in": lambda item, items: item in items,
}
_ARITHMETIC: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
}


@lru_cache(maxsize=4096)
def parse(matcher: str) -> ast.expr:
    source = matcher.replace("&&", "and").replace("||", "or")
    source = re.sub(r"!(?!=)", "not ", source)
    try:
        return ast.parse(source.strip(), mode="eval").body
    except SyntaxError as error:
        raise UnsupportedPolicyError(f"invalid expression: {matcher}") from error


def as_written(node: ast.expr) -> str:
    return re.sub(r"\b([rp]\d*)_(?=\w)", r"\1.", ast.unparse(node))


class MatcherEvaluator:
    def __init__(
        self,
        names: dict[str, Any],
        functions: dict[str, Callable[..., Any]],
        role_definitions: dict[str, Any],
    ) -> None:
        self.names = names
        self.functions = functions
        self.role_definitions = role_definitions

    def truth(self, node: ast.expr) -> Expression:
        match self.value(node):
            case RowValue() as row_value:
                return row_value.is_true()
            case bool() | Condition() | And() | Or() as expression:
                return expression
            case other:
                raise UnsupportedPolicyError(f"{as_written(node)} is {other!r}, not True or False")

    def value(self, node: ast.expr) -> Any:
        match node:
            case ast.Name(name) if name in self.names:
                return self.names[name]
            case ast.BoolOp(ast.And(), operands):
                return self.all_true(operands)
            case ast.BoolOp(ast.Or(), operands):
                return self.any_true(operands)
            case ast.UnaryOp(ast.Not(), operand):
                return negate(self.truth(operand))
            case ast.Call(ast.Name(name), arguments, []):
                return self.call(name, [self.operand(argument) for argument in arguments], node)
            case ast.Compare() if all(type(symbol) in _SYMBOLS for symbol in node.ops):
                return self.comparison(node)
            case ast.Attribute(owner, name) if not name.startswith("_"):
                return self.attribute(self.value(owner), name)
            case ast.Constant(value):
                return value
            case ast.Tuple(items) | ast.List(items):
                return tuple(self.known(item) for item in items)
            case ast.Subscript(owner, key):
                return self.known(owner)[self.known(key)]
            case ast.UnaryOp(ast.USub(), operand):
                return -self.known(operand)
            case ast.BinOp(left, symbol, right) if type(symbol) in _ARITHMETIC:
                return _ARITHMETIC[type(symbol)](self.known(left), self.known(right))
        raise UnsupportedPolicyError(f"not supported: {as_written(node)}")

    def operand(self, node: ast.expr) -> Any:
        value = self.value(node)
        if isinstance(value, (Condition, And, Or)):
            raise UnsupportedPolicyError(f"a condition used as a value: {as_written(node)}")
        return value

    def known(self, node: ast.expr) -> Any:
        value = self.operand(node)
        if isinstance(value, RowValue):
            raise UnsupportedPolicyError(f"not supported on the object: {as_written(node)}")
        return value

    def attribute(self, owner: Any, name: str) -> Any:
        return owner.attribute(name) if isinstance(owner, RowValue) else read_attribute(owner, name)

    def all_true(self, nodes: list[ast.expr]) -> Expression:
        found: list[Expression] = []
        for node in nodes:
            found.append(self.truth(node))
            if found[-1] is False:
                break
        return all_of(*found)

    def any_true(self, nodes: list[ast.expr]) -> Expression:
        found: list[Expression] = []
        for node in nodes:
            found.append(self.truth(node))
            if found[-1] is True:
                break
        return any_of(*found)

    def comparison(self, node: ast.Compare) -> Expression:
        operands = [self.operand(operand) for operand in (node.left, *node.comparators)]
        symbols = [_SYMBOLS[type(symbol)] for symbol in node.ops]
        return all_of(
            *(
                self.compare(left, symbol, right, node)
                for symbol, (left, right) in zip(symbols, pairwise(operands))
            )
        )

    def compare(self, left: Any, symbol: str, right: Any, node: ast.expr) -> Expression:
        if symbol in _POSITIVE:
            return negate(self.compare(left, _POSITIVE[symbol], right, node))
        match left, right:
            case RowValue(), RowValue():
                raise UnsupportedPolicyError(f"compares the object to itself: {as_written(node)}")
            case RowValue(), _:
                return self.compare_row(left, symbol, right, node)
            case _, RowValue():
                return self.compare_row(right, _SEEN_FROM_THE_RIGHT[symbol], left, node)
            case _:
                return bool(_KNOWN_COMPARISONS[symbol](left, right))

    def compare_row(
        self, row_value: RowValue, operator: str, value: Any, node: ast.expr
    ) -> Expression:
        if operator == "in":
            if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
                raise UnsupportedPolicyError(f"not a list of values: {as_written(node)}")
            value = tuple(value)
        return row_value.compare(operator, value)

    def call(self, name: str, arguments: list[Any], node: ast.expr) -> Any:
        if name == "eval":
            return self.rule(arguments[0])
        if name not in self.functions:
            raise UnsupportedPolicyError(f"unknown function: {as_written(node)}")
        match [index for index, argument in enumerate(arguments) if isinstance(argument, RowValue)]:
            case []:
                return self.run(name, arguments)
            case [position] if name in self.role_definitions:
                require_exact_names(self.role_definitions[name], position)
                return self.rows_with_role(name, arguments, position)
            case [0] if self.functions[name] is util.key_match_func:
                return self.rows_matching_key(*arguments)
        raise UnsupportedPolicyError(f"function has no translation: {as_written(node)}")

    def rule(self, text: Any) -> Expression:
        return self.truth(parse(util.escape_assertion(text)))

    def run(self, name: str, arguments: list[Any]) -> Any:
        return self.functions[name](*arguments)

    def rows_with_role(self, name: str, arguments: list[Any], position: int) -> Expression:
        definition, has_role = self.role_definitions[name], self.functions[name]
        return rows_with_role(definition, has_role, arguments, position)

    def rows_matching_key(self, row_value: RowValue, pattern: str) -> Expression:
        prefix, star, _ = pattern.partition("*")
        return row_value.compare("startswith" if star else "==", prefix)
