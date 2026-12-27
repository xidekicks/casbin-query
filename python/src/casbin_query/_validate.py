from __future__ import annotations

import ast
from collections.abc import Iterator, Sequence
from typing import Any

from ._expression import Expression, all_of, any_of
from ._matcher import MatcherEvaluator, as_written
from ._policy import Policy, reading
from ._row import RowValue
from .errors import UnsupportedPolicyError


class _FromTheRequest:
    def __getattr__(self, name: str) -> _FromTheRequest:
        return self

    def _stay_unknown(self, *_: Any) -> _FromTheRequest:
        return self

    def _maybe(self, *_: Any) -> bool:
        return True

    __getitem__ = __neg__ = _stay_unknown
    __add__ = __sub__ = __mul__ = __truediv__ = __mod__ = _stay_unknown
    __radd__ = __rsub__ = __rmul__ = __rtruediv__ = __rmod__ = _stay_unknown
    __lt__ = __le__ = __gt__ = __ge__ = __contains__ = _maybe
    __eq__ = __ne__ = _maybe
    __hash__ = object.__hash__


_FROM_THE_REQUEST = _FromTheRequest()


def _is_unknown(value: Any) -> bool:
    if isinstance(value, tuple):
        return any(map(_is_unknown, value))
    return value is _FROM_THE_REQUEST


class _MatcherChecker(MatcherEvaluator):
    def truth(self, node: ast.expr) -> Expression:
        return True if _is_unknown(self.value(node)) else super().truth(node)

    def all_true(self, nodes: list[ast.expr]) -> Expression:
        return all_of(*[self.truth(node) for node in nodes])

    def any_true(self, nodes: list[ast.expr]) -> Expression:
        return any_of(*[self.truth(node) for node in nodes])

    def compare_row(
        self, row_value: RowValue, operator: str, value: Any, node: ast.expr
    ) -> Expression:
        row_value.require_support_for(operator)
        if _is_unknown(value):
            return True
        found = super().compare_row(row_value, operator, value, node)
        if found is False:
            raise UnsupportedPolicyError(f"the types never match: {as_written(node)}")
        return found

    def rule(self, text: Any) -> Expression:
        return True if _is_unknown(text) else super().rule(text)

    def run(self, name: str, arguments: list[Any]) -> Any:
        return _FROM_THE_REQUEST if _is_unknown(tuple(arguments)) else super().run(name, arguments)

    def rows_with_role(self, name: str, arguments: list[Any], position: int) -> Expression:
        return True

    def rows_matching_key(self, row_value: RowValue, pattern: Any) -> Expression:
        row_value.require_support_for("startswith")
        return True


def check_every_rule(enforcer: Any, rows: Sequence[RowValue], object_name: str) -> None:
    with reading(enforcer) as enforcer:
        policy = Policy(enforcer)
        if f"r_{object_name}" not in policy.request_names:
            raise TypeError(f"the model's request has no {object_name!r}. Pass object_name")
        problems = list(_find_problems(policy, rows, f"r_{object_name}"))
    if problems:
        raise UnsupportedPolicyError("\n  ".join(["the policy has problems:", *problems]))


def _find_problems(policy: Policy, rows: Sequence[RowValue], object_name: str) -> Iterator[str]:
    unknown_rule: list[Any] = [_FROM_THE_REQUEST] * len(policy.rule_names)
    for rule in policy.rules or [unknown_rule]:
        reasons = [_why_it_fails(policy, rule, row, object_name) for row in rows]
        if all(reasons):
            label = ", ".join(rule) if policy.rules else "matcher"
            yield f"[{label}] {'; '.join(dict.fromkeys(filter(None, reasons)))}"


def _why_it_fails(
    policy: Policy, rule: Sequence[Any], row: RowValue, object_name: str
) -> str | None:
    requested = dict.fromkeys(policy.request_names, _FROM_THE_REQUEST)
    try:
        policy.match(requested | policy.names_in(rule) | {object_name: row}, _MatcherChecker)
        policy.combine([])
    except Exception as error:
        return str(error) or type(error).__name__
    return None
