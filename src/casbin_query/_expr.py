"""The small expression language shared by every backend.

A plan is ``True``, ``False`` or a tree of ``And``, ``Or``, ``Not`` and ``Cond``. It has three
truth values. A condition is *unknown* where Casbin itself would raise, such as ``None > 4`` or
``post.team.owner_id`` without a team. Unknown never grants access and never lifts a deny.
"""

from __future__ import annotations

import operator
from dataclasses import dataclass
from typing import Any, Optional, Union


@dataclass(frozen=True)
class Cond:
    op: str  # eq, lt, le, gt, ge, in, str_in, contains, startswith, truthy
    path: tuple[str, ...]
    value: Any = None


@dataclass(frozen=True)
class And:
    items: tuple[Any, ...]


@dataclass(frozen=True)
class Or:
    items: tuple[Any, ...]


@dataclass(frozen=True)
class Not:
    item: Any


Expr = Union[bool, Cond, And, Or, Not]


def negate(item: Expr) -> Expr:
    if isinstance(item, bool):
        return not item
    return item.item if isinstance(item, Not) else Not(item)


def all_of(*items: Expr) -> Expr:
    kept: list[Expr] = []
    for item in items:
        if item is False:
            return False
        if item is not True:
            kept.extend(item.items if isinstance(item, And) else (item,))
    if not kept:
        return True
    return kept[0] if len(kept) == 1 else And(tuple(kept))


def any_of(*items: Expr) -> Expr:
    """Join with OR. Equality tests on the same attribute collapse into one ``in``."""
    kept: list[Expr] = []
    values: dict[tuple[str, ...], dict[Any, None]] = {}
    for item in items:
        if item is True:
            return True
        if item is False:
            continue
        for part in item.items if isinstance(item, Or) else (item,):
            if isinstance(part, Cond) and part.op in ("eq", "in"):
                found = part.value if part.op == "in" else (part.value,)
                try:
                    values.setdefault(part.path, {}).update(dict.fromkeys(found))
                    continue
                except TypeError:  # an unhashable value
                    pass
            kept.append(part)
    for path, found in values.items():
        if len(found) == 1:
            kept.append(Cond("eq", path, next(iter(found))))
        elif found:
            kept.append(Cond("in", path, tuple(found)))
    if not kept:
        return False
    return kept[0] if len(kept) == 1 else Or(tuple(kept))


def get_attribute(value: Any, name: str) -> Any:
    """Read an attribute the way Casbin's evaluator does: attribute first, then dict key."""
    try:
        return getattr(value, name)
    except AttributeError:
        try:
            return value[name]
        except (KeyError, TypeError):
            pass
        raise


_ORDER = {"lt": operator.lt, "le": operator.le, "gt": operator.gt, "ge": operator.ge}


def evaluate(expr: Expr, obj: Any) -> Optional[bool]:
    """Evaluate a plan against one Python object. ``None`` means unknown."""
    if isinstance(expr, bool):
        return expr
    if isinstance(expr, Not):
        result = evaluate(expr.item, obj)
        return None if result is None else not result
    if isinstance(expr, (And, Or)):
        decisive = isinstance(expr, Or)
        unknown = False
        for item in expr.items:
            result = evaluate(item, obj)
            if result is decisive:
                return decisive
            unknown = unknown or result is None
        return None if unknown else not decisive
    value = obj
    for name in expr.path:
        if value is None:
            return None
        value = get_attribute(value, name)
    if expr.op == "eq":
        return bool(value == expr.value)
    if expr.op == "in":
        return value in expr.value
    if expr.op == "truthy":
        return bool(value)
    if expr.op == "str_in":
        return str(value) in expr.value
    if value is None:
        return None
    if expr.op == "contains":
        return expr.value in value
    if expr.op == "startswith":
        return bool(value[: len(expr.value)] == expr.value)
    return bool(_ORDER[expr.op](value, expr.value))
