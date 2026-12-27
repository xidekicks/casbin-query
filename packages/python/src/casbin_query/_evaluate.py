from __future__ import annotations

import operator
from collections.abc import Callable, Iterable
from typing import Any, TypeAlias

from ._expression import And, Condition, Expression, Or, Path

Answer: TypeAlias = bool | None
Test: TypeAlias = Callable[[Any, Any], bool]

ORDERINGS: dict[str, Test] = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}

_TESTS_THAT_ACCEPT_NONE: dict[str, Test] = {
    "==": operator.eq,
    "!=": operator.ne,
    "in": lambda value, accepted: value in accepted,
    "not in": lambda value, accepted: value not in accepted,
    "truthy": lambda value, _: bool(value),
    "falsy": lambda value, _: not value,
    "as text in": lambda value, accepted: str(value) in accepted,
    "as text not in": lambda value, accepted: str(value) not in accepted,
}
_TESTS_THAT_NEED_A_VALUE: dict[str, Test] = {
    **ORDERINGS,
    "contains": lambda values, wanted: wanted in values,
    "not contains": lambda values, wanted: wanted not in values,
    "startswith": lambda text, prefix: text[: len(prefix)] == prefix,
    "not startswith": lambda text, prefix: text[: len(prefix)] != prefix,
}


class _MissingObjectError(Exception):
    pass


def evaluate(expression: Expression, obj: Any) -> Answer:
    match expression:
        case bool():
            return expression
        case And(parts):
            return _pick_first((False, None, True), (evaluate(part, obj) for part in parts))
        case Or(parts):
            return _pick_first((True, None, False), (evaluate(part, obj) for part in parts))
        case Condition():
            return _evaluate_condition(expression, obj)


def read_attribute(owner: Any, name: str) -> Any:
    try:
        return getattr(owner, name)
    except AttributeError:
        if isinstance(owner, dict) and name in owner:
            return owner[name]
        raise


def _pick_first(in_order: tuple[Answer, ...], answers: Iterable[Answer]) -> Answer:
    given = set(answers)
    return next(answer for answer in in_order if answer in given)


def _evaluate_condition(condition: Condition, obj: Any) -> Answer:
    try:
        value = _read_path(condition.path, obj)
    except _MissingObjectError:
        return None
    if condition.operator in _TESTS_THAT_ACCEPT_NONE:
        return bool(_TESTS_THAT_ACCEPT_NONE[condition.operator](value, condition.value))
    if value is None:
        return None
    return bool(_TESTS_THAT_NEED_A_VALUE[condition.operator](value, condition.value))


def _read_path(path: Path, value: Any) -> Any:
    for name in path:
        if value is None:
            raise _MissingObjectError
        value = read_attribute(value, name)
    return value
