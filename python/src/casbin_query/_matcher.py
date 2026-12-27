from __future__ import annotations

import ast
import operator
import re
from collections.abc import Callable, Iterable
from functools import lru_cache
from itertools import pairwise
from typing import Any

from casbin import util

from ._errors import UnsupportedPolicyError
from ._evaluate import ORDERINGS, read_attribute
from ._expression import And, Condition, Expression, Or, all_of, any_of, negate
from ._roles import find_rows_with_role, require_exact_names
from ._row import RowValue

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
_POSITIVE_SYMBOLS = {"!=": "==", "not in": "in"}
_MIRRORED_SYMBOLS = {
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


def unparse(node: ast.expr) -> str:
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

    def evaluate_condition(self, node: ast.expr) -> Expression:
        match self.evaluate(node):
            case RowValue() as row_value:
                return row_value.to_condition()
            case bool() | Condition() | And() | Or() as expression:
                return expression
            case other:
                raise UnsupportedPolicyError(f"{unparse(node)} is {other!r}, not True or False")

    def evaluate(self, node: ast.expr) -> Any:
        match node:
            case ast.Name(name) if name in self.names:
                return self.names[name]
            case ast.BoolOp(ast.And(), operands):
                return self.evaluate_all(operands)
            case ast.BoolOp(ast.Or(), operands):
                return self.evaluate_any(operands)
            case ast.UnaryOp(ast.Not(), operand):
                return negate(self.evaluate_condition(operand))
            case ast.Call(ast.Name(name), arguments, []):
                return self.evaluate_call(
                    name, [self.evaluate_operand(argument) for argument in arguments], node
                )
            case ast.Compare() if all(type(symbol) in _SYMBOLS for symbol in node.ops):
                return self.evaluate_comparison(node)
            case ast.Attribute(owner, name) if not name.startswith("_"):
                return self.evaluate_attribute(self.evaluate(owner), name)
            case ast.Constant(value):
                return value
            case ast.Tuple(items) | ast.List(items):
                return tuple(self.evaluate_known(item) for item in items)
            case ast.Subscript(owner, key):
                return self.evaluate_known(owner)[self.evaluate_known(key)]
            case ast.UnaryOp(ast.USub(), operand):
                return -self.evaluate_known(operand)
            case ast.BinOp(left, symbol, right) if type(symbol) in _ARITHMETIC:
                return _ARITHMETIC[type(symbol)](
                    self.evaluate_known(left), self.evaluate_known(right)
                )
        raise UnsupportedPolicyError(f"not supported: {unparse(node)}")

    def evaluate_operand(self, node: ast.expr) -> Any:
        value = self.evaluate(node)
        if isinstance(value, (Condition, And, Or)):
            raise UnsupportedPolicyError(f"a condition used as a value: {unparse(node)}")
        return value

    def evaluate_known(self, node: ast.expr) -> Any:
        value = self.evaluate_operand(node)
        if isinstance(value, RowValue):
            raise UnsupportedPolicyError(f"not supported on the object: {unparse(node)}")
        return value

    def evaluate_attribute(self, owner: Any, name: str) -> Any:
        return (
            owner.get_attribute(name)
            if isinstance(owner, RowValue)
            else read_attribute(owner, name)
        )

    def evaluate_all(self, nodes: list[ast.expr]) -> Expression:
        found: list[Expression] = []
        for node in nodes:
            found.append(self.evaluate_condition(node))
            if found[-1] is False:
                break
        return all_of(*found)

    def evaluate_any(self, nodes: list[ast.expr]) -> Expression:
        found: list[Expression] = []
        for node in nodes:
            found.append(self.evaluate_condition(node))
            if found[-1] is True:
                break
        return any_of(*found)

    def evaluate_comparison(self, node: ast.Compare) -> Expression:
        operands = [self.evaluate_operand(operand) for operand in (node.left, *node.comparators)]
        symbols = [_SYMBOLS[type(symbol)] for symbol in node.ops]
        return all_of(
            *(
                self.compare(left, symbol, right, node)
                for symbol, (left, right) in zip(symbols, pairwise(operands))
            )
        )

    def compare(self, left: Any, symbol: str, right: Any, node: ast.expr) -> Expression:
        if symbol in _POSITIVE_SYMBOLS:
            return negate(self.compare(left, _POSITIVE_SYMBOLS[symbol], right, node))
        match left, right:
            case RowValue(), RowValue():
                raise UnsupportedPolicyError(f"compares the object to itself: {unparse(node)}")
            case RowValue(), _:
                return self.compare_row(left, symbol, right, node)
            case _, RowValue():
                return self.compare_row(right, _MIRRORED_SYMBOLS[symbol], left, node)
            case _:
                return bool(_KNOWN_COMPARISONS[symbol](left, right))

    def compare_row(
        self, row_value: RowValue, symbol: str, value: Any, node: ast.expr
    ) -> Expression:
        if symbol == "in":
            if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
                raise UnsupportedPolicyError(f"not a list of values: {unparse(node)}")
            value = tuple(value)
        return row_value.compare(symbol, value)

    def evaluate_call(self, name: str, arguments: list[Any], node: ast.expr) -> Any:
        if name == "eval":
            return self.evaluate_rule(arguments[0])
        if name not in self.functions:
            raise UnsupportedPolicyError(f"unknown function: {unparse(node)}")
        match [index for index, argument in enumerate(arguments) if isinstance(argument, RowValue)]:
            case []:
                return self.call_function(name, arguments)
            case [position] if name in self.role_definitions:
                require_exact_names(self.role_definitions[name], position)
                return self.find_rows_with_role(name, arguments, position)
            case [0] if self.functions[name] is util.key_match_func:
                return self.find_rows_matching_key(*arguments)
        raise UnsupportedPolicyError(f"function has no translation: {unparse(node)}")

    def evaluate_rule(self, text: Any) -> Expression:
        return self.evaluate_condition(parse(util.escape_assertion(text)))

    def call_function(self, name: str, arguments: list[Any]) -> Any:
        return self.functions[name](*arguments)

    def find_rows_with_role(self, name: str, arguments: list[Any], position: int) -> Expression:
        definition, has_role = self.role_definitions[name], self.functions[name]
        return find_rows_with_role(definition, has_role, arguments, position)

    def find_rows_matching_key(self, row_value: RowValue, pattern: str) -> Expression:
        prefix, star, _ = pattern.partition("*")
        return row_value.compare("startswith" if star else "==", prefix)
