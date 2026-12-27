"""Casbin policies as SQLAlchemy ``WHERE`` conditions."""

from __future__ import annotations

__all__ = ["get_conditions_for_user", "get_filter_for_user", "validate_policy"]

from collections.abc import Callable
from typing import Any

from sqlalchemy import ColumnElement, inspect
from sqlalchemy.orm import QueryableAttribute
from sqlalchemy.orm.util import AliasedClass

from .._policy import find_allowed_rows
from .._row import RowValue
from .._serialize import serialize
from .._validate import check_every_rule
from ._render import render
from ._rows import ColumnValue, RelatedRow


def get_filter_for_user(enforcer: Any, *request: Any) -> ColumnElement[bool]:
    """Return the ``WHERE`` condition for the rows a user may access.

    Takes the arguments of ``enforcer.enforce`` with the mapped class in the place of the object::

        enforcer.enforce(user, post, "read")
        select(Post).where(get_filter_for_user(enforcer, user, Post, "read"))

    If the model compares the object as a string, pass the column that holds the string, such as
    ``Document.path`` or ``cast(Post.id, String)``.

    Raises ``UnsupportedPolicyError`` if the policy has no exact translation.
    """
    positions = [index for index, value in enumerate(request) if _is_target(value)]
    if len(positions) != 1:
        raise TypeError("pass exactly one mapped class or column, in the place of the object")
    [position] = positions
    target = request[position]
    return render(find_allowed_rows(enforcer, request, position, _make_row(target)), target)


def get_conditions_for_user(
    enforcer: Any, *request: Any, rename: Callable[[str], str] = str
) -> dict[str, dict[str, Any]]:
    """Return what a user may do as JSON, for the npm package ``casbin-query`` in the browser.

    Takes the arguments of ``enforcer.enforce`` with a list of mapped classes in the place of the
    object, and a list of actions::

        get_conditions_for_user(enforcer, user, [Post, Comment], ["read", "update"])

    If your API renames fields, pass the function that does it, such as ``rename=to_camel`` from
    ``pydantic.alias_generators``.

    The result holds the conditions of this user only. Use it to show or hide buttons. The server
    still has to check every request.
    """
    lists = [index for index, value in enumerate(request) if isinstance(value, (list, tuple))]
    if len(lists) != 2 or not all(map(_has_name, request[lists[0]])):
        raise TypeError("pass a list of mapped classes and a list of actions")
    position, action_position = lists
    conditions: dict[str, dict[str, Any]] = {}
    for target in request[position]:
        name, row = _name_row(target)
        for action in request[action_position]:
            single = [*request]
            single[position], single[action_position] = target, action
            allowed = find_allowed_rows(enforcer, single, position, row)
            conditions.setdefault(name, {})[action] = serialize(allowed, rename)
    return conditions


def validate_policy(enforcer: Any, *targets: Any, object_name: str = "obj") -> None:
    """Check every rule of a policy, for example when the application starts.

    Raises ``UnsupportedPolicyError`` with all problems: a misspelled column, a function without a
    translation, a column compared with a value of another type. If the policy covers several
    models, pass all of them. A rule passes if it works for at least one.
    """
    if not targets or not all(map(_is_target, targets)):
        raise TypeError("pass the mapped classes or columns that the policy is about")
    check_every_rule(enforcer, [_make_row(target) for target in targets], object_name)


def _is_target(value: Any) -> bool:
    return isinstance(value, (ColumnElement, QueryableAttribute)) or _is_mapped_class(value)


def _is_mapped_class(value: Any) -> bool:
    return isinstance(value, (type, AliasedClass)) and inspect(value, raiseerr=False) is not None


def _has_name(target: Any) -> bool:
    return isinstance(target, QueryableAttribute) or _is_mapped_class(target)


def _name_row(target: Any) -> tuple[str, RowValue]:
    if isinstance(target, QueryableAttribute):
        return target.class_.__name__, ColumnValue(target, (target.key,))
    return inspect(target).mapper.class_.__name__, RelatedRow(target)


def _make_row(target: Any) -> RowValue:
    return RelatedRow(target) if _is_mapped_class(target) else ColumnValue(target)
