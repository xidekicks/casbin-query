from __future__ import annotations

from collections import defaultdict
from collections.abc import Hashable, Iterable
from dataclasses import dataclass
from typing import Any, TypeAlias

Path: TypeAlias = tuple[str, ...]


@dataclass(frozen=True)
class Condition:
    path: Path
    operator: str
    value: Any = None


@dataclass(frozen=True)
class And:
    parts: tuple[Expression, ...]


@dataclass(frozen=True)
class Or:
    parts: tuple[Expression, ...]


Expression: TypeAlias = bool | Condition | And | Or

_NEGATIVE_OPERATORS = {
    "==": "!=",
    "<": ">=",
    "<=": ">",
    "in": "not in",
    "contains": "not contains",
    "startswith": "not startswith",
    "truthy": "falsy",
    "as text in": "as text not in",
}
_OPPOSITE_OPERATORS = _NEGATIVE_OPERATORS | {
    negative: positive for positive, negative in _NEGATIVE_OPERATORS.items()
}


def negate(expression: Expression) -> Expression:
    match expression:
        case bool():
            return not expression
        case And(parts):
            return any_of(*map(negate, parts))
        case Or(parts):
            return all_of(*map(negate, parts))
        case Condition(path, operator, value):
            return Condition(path, _OPPOSITE_OPERATORS[operator], value)


def all_of(*expressions: Expression) -> Expression:
    parts = _flatten(expressions, And)
    if False in parts:
        return False
    return _join(And, [part for part in parts if part is not True], if_empty=True)


def any_of(*expressions: Expression) -> Expression:
    parts = _flatten(expressions, Or)
    if True in parts:
        return True
    equalities = [part for part in parts if _is_mergeable_equality(part)]
    others = [part for part in parts if part is not False and not _is_mergeable_equality(part)]
    return _join(Or, [*others, *_merge_by_path(equalities)], if_empty=False)


def _flatten(expressions: Iterable[Expression], join: type[And | Or]) -> list[Any]:
    flat: list[Any] = []
    for expression in expressions:
        flat.extend(expression.parts if isinstance(expression, join) else [expression])
    return flat


def _join(join: type[And | Or], parts: list[Any], *, if_empty: bool) -> Expression:
    match parts:
        case []:
            return if_empty
        case [only]:
            return only
        case _:
            return join(tuple(parts))


def _is_mergeable_equality(part: Any) -> bool:
    return (
        isinstance(part, Condition)
        and part.operator in ("==", "in")
        and part.value is not None
        and all(isinstance(value, Hashable) for value in _get_accepted_values(part))
    )


def _get_accepted_values(equality: Condition) -> tuple[Any, ...]:
    return equality.value if equality.operator == "in" else (equality.value,)


def _merge_by_path(equalities: Iterable[Condition]) -> list[Condition]:
    accepted: dict[Path, dict[Any, None]] = defaultdict(dict)
    for equality in equalities:
        accepted[equality.path].update(dict.fromkeys(_get_accepted_values(equality)))
    return [_build_equality(path, tuple(values)) for path, values in accepted.items() if values]


def _build_equality(path: Path, values: tuple[Any, ...]) -> Condition:
    if len(values) == 1:
        return Condition(path, "==", values[0])
    return Condition(path, "in", values)
