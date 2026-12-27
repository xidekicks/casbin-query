from __future__ import annotations

import ast
from collections.abc import Iterator, Sequence
from typing import Any

from ._errors import UnsupportedPolicyError
from ._expression import Expression, all_of, any_of
from ._matcher import MatcherEvaluator, unparse
from ._policy import Policy, read_locked
from ._row import RowValue


class _UnknownValue:
    def __getattr__(self, name: str) -> _UnknownValue:
        return self

    def _return_unknown(self, *_: Any) -> _UnknownValue:
        return self

    def _return_true(self, *_: Any) -> bool:
        return True

    __getitem__ = __neg__ = _return_unknown
    __add__ = __sub__ = __mul__ = __truediv__ = __mod__ = _return_unknown
    __radd__ = __rsub__ = __rmul__ = __rtruediv__ = __rmod__ = _return_unknown
    __lt__ = __le__ = __gt__ = __ge__ = __contains__ = _return_true
    __eq__ = __ne__ = _return_true
    __hash__ = object.__hash__


_UNKNOWN_VALUE = _UnknownValue()


def _is_unknown(value: Any) -> bool:
    if isinstance(value, tuple):
        return any(map(_is_unknown, value))
    return value is _UNKNOWN_VALUE


class _MatcherChecker(MatcherEvaluator):
    def evaluate_condition(self, node: ast.expr) -> Expression:
        return True if _is_unknown(self.evaluate(node)) else super().evaluate_condition(node)

    def evaluate_all(self, nodes: list[ast.expr]) -> Expression:
        return all_of(*[self.evaluate_condition(node) for node in nodes])

    def evaluate_any(self, nodes: list[ast.expr]) -> Expression:
        return any_of(*[self.evaluate_condition(node) for node in nodes])

    def compare_row(
        self, row_value: RowValue, symbol: str, value: Any, node: ast.expr
    ) -> Expression:
        row_value.require_support_for(symbol)
        if _is_unknown(value):
            return True
        found = super().compare_row(row_value, symbol, value, node)
        if found is False:
            raise UnsupportedPolicyError(f"the types never match: {unparse(node)}")
        return found

    def evaluate_rule(self, text: Any) -> Expression:
        return True if _is_unknown(text) else super().evaluate_rule(text)

    def call_function(self, name: str, arguments: list[Any]) -> Any:
        return (
            _UNKNOWN_VALUE
            if _is_unknown(tuple(arguments))
            else super().call_function(name, arguments)
        )

    def find_rows_with_role(self, name: str, arguments: list[Any], position: int) -> Expression:
        return True

    def find_rows_matching_key(self, row_value: RowValue, pattern: Any) -> Expression:
        row_value.require_support_for("startswith")
        return True


def check_every_rule(enforcer: Any, rows: Sequence[RowValue], object_name: str) -> None:
    with read_locked(enforcer) as enforcer:
        policy = Policy(enforcer)
        if f"r_{object_name}" not in policy.request_names:
            raise TypeError(f"the model's request has no {object_name!r}. Pass object_name")
        problems = list(_find_problems(policy, rows, f"r_{object_name}"))
    if problems:
        raise UnsupportedPolicyError("\n  ".join(["the policy has problems:", *problems]))


def _find_problems(policy: Policy, rows: Sequence[RowValue], object_name: str) -> Iterator[str]:
    unknown_rule: list[Any] = [_UNKNOWN_VALUE] * len(policy.rule_names)
    for rule in policy.rules or [unknown_rule]:
        reasons = [_explain_failure(policy, rule, row, object_name) for row in rows]
        if all(reasons):
            label = ", ".join(rule) if policy.rules else "matcher"
            yield f"[{label}] {'; '.join(dict.fromkeys(filter(None, reasons)))}"


def _explain_failure(
    policy: Policy, rule: Sequence[Any], row: RowValue, object_name: str
) -> str | None:
    requested = dict.fromkeys(policy.request_names, _UNKNOWN_VALUE)
    try:
        policy.evaluate_matcher(
            requested | policy.bind_rule(rule) | {object_name: row}, _MatcherChecker
        )
        policy.combine_matches([])
    except Exception as error:
        return str(error) or type(error).__name__
    return None
