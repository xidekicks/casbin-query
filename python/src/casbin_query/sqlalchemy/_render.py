from __future__ import annotations

from typing import Any

from sqlalchemy import Column, ColumnElement, Select, and_, false, func, inspect, or_, select, true
from sqlalchemy.orm import QueryableAttribute
from sqlalchemy.orm.exc import UnmappedColumnError
from sqlalchemy.sql import operators
from sqlalchemy.sql.elements import BinaryExpression

from .._evaluate import ORDERINGS
from .._expression import And, Condition, Expression, Or, Path


def render(expression: Expression, target: Any) -> ColumnElement[bool]:
    match expression:
        case bool():
            return true() if expression else false()
        case And(parts):
            return and_(*(render(part, target) for part in parts))
        case Or(parts):
            return or_(*(render(part, target) for part in parts))
        case Condition(path, operator, value):
            return _render_condition(target, path, operator, value)


def _render_condition(target: Any, path: Path, operator: str, value: Any) -> ColumnElement[bool]:
    match path:
        case ():
            return _render_comparison(target, operator, value)
        case (name,) if operator == "contains":
            return _render_contains(target, name, value)
        case (name,) if operator == "not contains":
            return ~func.coalesce(_render_contains(target, name, value), false())
        case (name,):
            return _render_comparison(getattr(target, name), operator, value)
        case (name, *rest):
            relationship = _get_relationship(target, name)
            related = relationship.mapper.class_
            on_related = _render_condition(related, tuple(rest), operator, value)
            return _render_related(target, relationship, on_related)
    raise AssertionError(path)


def _render_comparison(column: Any, operator: str, value: Any) -> ColumnElement[bool]:
    match operator, value:
        case "==", None:
            return column.is_(None)
        case "!=", None:
            return column.is_not(None)
        case "==", _:
            return column == value
        case "!=", _:
            return _include_null(column, column != value)
        case "in", _:
            return column.in_(value)
        case "not in", _:
            return _include_null(column, column.not_in(value))
        case "startswith", _:
            return func.substr(column, 1, len(value)) == value
        case "not startswith", _:
            return func.substr(column, 1, len(value)) != value
        case _:
            return ORDERINGS[operator](column, value)  # type: ignore[return-value]


def _include_null(column: Any, condition: ColumnElement[bool]) -> ColumnElement[bool]:
    return or_(condition, column.is_(None)) if _is_nullable(column) else condition


def _is_nullable(column: Any) -> bool:
    if isinstance(column, QueryableAttribute):
        column = column.property.columns[0]
    return getattr(column, "nullable", True)


def _render_contains(target: Any, name: str, value: Any) -> ColumnElement[bool]:
    proxy = getattr(target, name)
    relationship = _get_relationship(target, proxy.target_collection)
    item = getattr(relationship.mapper.class_, proxy.value_attr)
    return _render_related(target, relationship, _render_comparison(item, "==", value))


def _render_related(
    target: Any, relationship: Any, on_related: ColumnElement[bool]
) -> ColumnElement[bool]:
    try:
        key, related_keys = _select_related_keys(target, relationship)
    except (_ComplexJoinError, UnmappedColumnError):
        attribute = getattr(target, relationship.key)
        return (attribute.any if relationship.uselist else attribute.has)(on_related)
    return key.in_(related_keys.where(on_related).correlate(None))


class _ComplexJoinError(Exception):
    pass


def _select_related_keys(target: Any, relationship: Any) -> tuple[Any, Select[Any]]:
    if not _is_simple_join(relationship):
        raise _ComplexJoinError
    related = relationship.mapper.class_
    if relationship.secondary is None:
        [(local, remote)] = relationship.local_remote_pairs
        return _get_mapped_attribute(target, local), select(_get_mapped_attribute(related, remote))
    [(local, link)] = relationship.synchronize_pairs
    links = select(link).select_from(relationship.secondary)
    return _get_mapped_attribute(target, local), links.join(related, relationship.secondaryjoin)


def _is_simple_join(relationship: Any) -> bool:
    join = relationship.primaryjoin
    return (
        isinstance(join, BinaryExpression)
        and join.operator is operators.eq
        and isinstance(join.left, Column)
        and isinstance(join.right, Column)
    )


def _get_relationship(target: Any, name: str) -> Any:
    return inspect(target).mapper.relationships[name]


def _get_mapped_attribute(entity: Any, column: Any) -> Any:
    return getattr(entity, inspect(entity).mapper.get_property_by_column(column).key)
