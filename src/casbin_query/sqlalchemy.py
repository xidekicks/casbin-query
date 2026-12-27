"""SQLAlchemy backend: Casbin policies as ``WHERE`` conditions."""

from __future__ import annotations

import datetime
import decimal
import math
import uuid
from typing import Any

from sqlalchemy import ColumnElement, and_, false, func, inspect, or_, select, true
from sqlalchemy import types as sqltypes
from sqlalchemy.ext.associationproxy import AssociationProxy
from sqlalchemy.orm import Mapper, QueryableAttribute
from sqlalchemy.orm.exc import UnmappedColumnError
from sqlalchemy.orm.util import AliasedClass
from sqlalchemy.schema import Column
from sqlalchemy.sql import operators
from sqlalchemy.sql.elements import BinaryExpression

from ._expr import And, Cond, Expr, Not, any_of
from ._planner import Resource, plan
from ._validate import validate
from .errors import UnsupportedPolicyError

__all__ = ["get_filter_for_user", "validate_policy"]

_NUMBERS = (int, float, decimal.Decimal)
_ORDERED = (*_NUMBERS, datetime.datetime, datetime.date, datetime.time, datetime.timedelta)
_COMPARABLE = (*_ORDERED, bool, str, bytes, uuid.UUID)
# A type that overrides one of these may make two different Python values equal in the database.
_CONVERSIONS = (
    "bind_expression",
    "bind_processor",
    "column_expression",
    "process_bind_param",
    "process_result_value",
    "result_processor",
)
_NEVER = object()  # the value cannot equal anything the column holds


def get_filter_for_user(enforcer: Any, *request: Any) -> ColumnElement[bool]:
    """Return the ``WHERE`` condition for the rows a user may access.

    Takes the arguments of ``enforcer.enforce`` with the mapped class in place of the object::

        enforcer.enforce(user, post, "read")                       # may the user read this post?
        select(Post).where(get_filter_for_user(enforcer, user, Post, "read"))  # which ones?

    If the model compares the object as a string, pass the column that holds the string, such as
    ``Document.path`` or ``cast(Post.id, String)``.

    Raises ``UnsupportedPolicyError`` if the policy has no exact translation. It never returns a
    condition that lets through a row for which ``enforce`` returns ``False``.
    """
    places = [index for index, value in enumerate(request) if _is_target(value)]
    if len(places) != 1:
        raise TypeError("pass exactly one mapped class or column, in the place of the object")
    target = request[places[0]]
    return _render(plan(enforcer, request, places[0], _resource(target)), target, False)


def validate_policy(enforcer: Any, *targets: Any, object_name: str = "obj") -> None:
    """Check a whole policy without a user, for example when the application starts.

    Raises ``UnsupportedPolicyError`` that lists every rule with a problem: a misspelled column, a
    function without a translation, a column compared with a value of another type. If the policy
    covers several models, pass all of them. A rule passes if it works for at least one.
    """
    if not targets or not all(_is_target(target) for target in targets):
        raise TypeError("pass the mapped classes or columns that the policy is about")
    validate(enforcer, [_resource(target) for target in targets], object_name)


def _is_entity(value: Any) -> bool:
    return isinstance(value, (type, AliasedClass)) and inspect(value, raiseerr=False) is not None


def _is_target(value: Any) -> bool:
    return isinstance(value, (ColumnElement, QueryableAttribute)) or _is_entity(value)


def _resource(target: Any) -> Resource:
    return _Entity(target) if _is_entity(target) else _Scalar(target)


# Planning: which attributes exist, and which values can be compared with them.


class _Entity(Resource):
    """A mapped class, or a to-one relationship that leads to one."""

    def __init__(self, entity: Any, path: tuple[str, ...] = ()) -> None:
        super().__init__(path)
        self.entity = entity

    def attribute(self, name: str) -> Resource:
        mapper = _mapper(self.entity)
        path = (*self.path, name)
        if name in mapper.column_attrs:
            return _Scalar(getattr(self.entity, name), path)
        if name in mapper.relationships:
            relationship = mapper.relationships[name]
            if relationship.uselist:
                raise UnsupportedPolicyError(
                    f"{mapper.class_.__name__}.{name} is a list of objects. "
                    "Compare one of its columns through an association_proxy"
                )
            return _Entity(relationship.mapper.class_, path)
        if isinstance(mapper.all_orm_descriptors.get(name), AssociationProxy):
            proxy = getattr(self.entity, name)
            target = mapper.relationships.get(proxy.target_collection)
            if target is None or proxy.value_attr not in target.mapper.column_attrs:
                raise UnsupportedPolicyError(f"{mapper.class_.__name__}.{name} is not a column")
            if not target.uselist:
                path_to_use = f"{proxy.target_collection}.{proxy.value_attr}"
                raise UnsupportedPolicyError(f"write {path_to_use} instead of the proxy {name}")
            return _Collection(getattr(target.mapper.class_, proxy.value_attr), path)
        raise UnsupportedPolicyError(f"{mapper.class_.__name__} has no column {name!r}")

    def check(self, op: str) -> None:
        raise UnsupportedPolicyError(
            f"{'.'.join(self.path) or 'the object'} is a {_mapper(self.entity).class_.__name__}. "
            "Compare one of its columns, or pass a column in the place of the object"
        )

    def condition(self, op: str, value: Any) -> Expr:
        self.check(op)
        return False

    def truth(self) -> Expr:
        return self.condition("truthy", None)


class _Scalar(Resource):
    """One column or SQL expression."""

    def __init__(self, expression: Any, path: tuple[str, ...] = ()) -> None:
        super().__init__(path)
        self.type = expression.type
        self.name = str(expression)

    def attribute(self, name: str) -> Resource:
        raise UnsupportedPolicyError(f"{self.name} is a column and has no attribute {name!r}")

    def python_type(self) -> type:
        plain = self.type
        if isinstance(plain, sqltypes.TypeDecorator):
            if any(
                getattr(type(plain), name) is not getattr(sqltypes.TypeDecorator, name)
                for name in _CONVERSIONS
            ):
                raise UnsupportedPolicyError(f"{self.name} converts its values ({self.type!r})")
            plain = plain.impl_instance
        try:
            found = plain.python_type
        except NotImplementedError:
            found = object
        if not isinstance(self.type, sqltypes.Enum) and not issubclass(found, _COMPARABLE):
            raise UnsupportedPolicyError(f"{self.name} has the type {self.type!r}")
        return found

    def check(self, op: str) -> None:
        kind, is_enum = self.python_type(), isinstance(self.type, sqltypes.Enum)
        if op == "contains":
            raise UnsupportedPolicyError(f"{self.name} is one value, not a list")
        if op == "startswith" and (is_enum or kind is not str):
            raise UnsupportedPolicyError(f"{self.name} is not a string column")
        if op in ("lt", "le", "gt", "ge") and (
            is_enum or kind is bool or not issubclass(kind, _ORDERED)
        ):
            raise UnsupportedPolicyError(
                f"{self.name} may be ordered differently in Python and in the database"
            )

    def convert(self, value: Any) -> Any:
        """Databases may treat 5 and '5' as equal. Python does not, so neither may the query."""
        kind = self.python_type()
        if isinstance(self.type, sqltypes.Enum):
            if self.type.enum_class is None:
                return value if value in self.type.enums else _NEVER
            return next((member for member in self.type.enum_class if member == value), _NEVER)
        if kind is bool or issubclass(kind, _NUMBERS):
            # Also exact between kinds: a driver may round 1.5 to match an integer column.
            if not isinstance(value, _NUMBERS):
                return _NEVER
            try:
                found = kind(value)
            except (ValueError, ArithmeticError):  # nan and infinity
                return _NEVER
            return found if found == value else _NEVER
        if kind is datetime.date and isinstance(value, datetime.datetime):
            return _NEVER
        return value if isinstance(value, kind) else _NEVER

    def condition(self, op: str, value: Any) -> Expr:
        self.check(op)
        if op in ("in", "str_in"):
            convert = self.from_string if op == "str_in" else self.convert
            items = [None if item is None else convert(item) for item in value]
            return any_of(*(Cond("eq", self.path, item) for item in items if item is not _NEVER))
        if op == "startswith":
            return Cond(op, self.path, value)
        found = None if value is None else self.convert(value)
        if op == "eq":
            return False if found is _NEVER else Cond(op, self.path, found)
        if found is _NEVER and isinstance(value, _NUMBERS) and math.isfinite(value):
            # Between two values of the column: x > 1.5 is x > 1 for integers.
            if self.python_type() is int:
                return Cond("gt" if op in ("gt", "ge") else "le", self.path, math.floor(value))
        if found is None or found is _NEVER:
            raise UnsupportedPolicyError(f"{self.name} cannot be ordered against {value!r}")
        return Cond(op, self.path, found)

    def from_string(self, value: str) -> Any:
        """The column value that ``str()`` turns into ``value``."""
        kind = self.python_type()
        if isinstance(self.type, sqltypes.Enum) or kind not in (str, int, uuid.UUID):
            raise UnsupportedPolicyError(f"{self.name} cannot be looked up as a string")
        try:
            found = kind(value)
        except ValueError:
            return _NEVER
        return found if str(found) == value else _NEVER

    def truth(self) -> Expr:
        if self.python_type() is not bool:
            raise UnsupportedPolicyError(f"{self.name} is not a boolean column. Compare it instead")
        return Cond("eq", self.path, True)


class _Collection(_Scalar):
    """The values of a to-many relationship, reached through an association proxy."""

    def check(self, op: str) -> None:
        if op != "contains":
            raise UnsupportedPolicyError(f"{'.'.join(self.path)} is a list. Use 'value in list'")
        self.python_type()

    def condition(self, op: str, value: Any) -> Expr:
        self.check(op)
        found = None if value is None else self.convert(value)
        return False if found is _NEVER else Cond(op, self.path, found)

    def truth(self) -> Expr:
        self.check("truthy")
        return False


# Rendering. NOT is pushed down to the columns, for two reasons: a plain comparison can use an
# index, and each comparison can decide for itself what NULL means. Unknown is false either way.


def _render(expr: Expr, target: Any, negated: bool) -> ColumnElement[bool]:
    if isinstance(expr, bool):
        return true() if expr is not negated else false()
    if isinstance(expr, Not):
        return _render(expr.item, target, not negated)
    if isinstance(expr, Cond):
        return _condition(target, expr.path, expr.op, expr.value, negated)
    join = and_ if isinstance(expr, And) is not negated else or_
    return join(*(_render(item, target, negated) for item in expr.items))


def _condition(
    target: Any, path: tuple[str, ...], op: str, value: Any, negated: bool
) -> ColumnElement[bool]:
    if not path:
        return _compare(target, op, value, negated)
    name, *rest = path
    if rest:
        related = _mapper(target).relationships[name].mapper.class_
        return _follow(target, name, _condition(related, tuple(rest), op, value, negated))
    if op == "contains":
        return _contains(target, name, value, negated)
    return _compare(getattr(target, name), op, value, negated)


def _compare(column: Any, op: str, value: Any, negated: bool) -> ColumnElement[bool]:
    if op == "eq" and value is None:
        return column.is_not(None) if negated else column.is_(None)
    if op in ("eq", "in"):
        if op == "eq":
            found, missing = column == value, column != value
        else:
            values = [item for item in value if item is not None]
            found, missing = column.in_(values), column.not_in(values)
            if len(values) != len(value):  # None is one of the values
                return (
                    and_(missing, column.is_not(None)) if negated else or_(found, column.is_(None))
                )
        if not negated:
            return found
        return or_(missing, column.is_(None)) if _nullable(column) else missing
    if op == "startswith":
        # LIKE ignores case on some databases, and would need escaping.
        if not value:
            return false() if negated else column.is_not(None)
        start = func.substr(column, 1, len(value))
        return start != value if negated else start == value
    if negated:
        op = {"lt": "ge", "ge": "lt", "gt": "le", "le": "gt"}[op]
    return getattr(operators, op)(column, value)


def _follow(target: Any, name: str, inner: ColumnElement[bool]) -> ColumnElement[bool]:
    """Rows whose related object matches ``inner``. A row without one never matches."""
    relationship = _mapper(target).relationships[name]
    pair = _simple_join(relationship)
    if pair is not None:
        local = _attribute(target, pair[0])
        remote = _attribute(relationship.mapper.class_, pair[1])
        if local is not None and remote is not None:
            # IN lets the database run the subquery once. EXISTS under OR runs it for every row.
            return local.in_(select(remote).where(inner, remote.is_not(None)).correlate(None))
    return getattr(target, name).has(inner)


def _contains(target: Any, name: str, value: Any, negated: bool) -> ColumnElement[bool]:
    proxy = getattr(target, name)
    relationship = _mapper(target).relationships[proxy.target_collection]
    related = relationship.mapper.class_
    inner = _compare(getattr(related, proxy.value_attr), "eq", value, False)
    pair = _simple_join(relationship)
    if pair is not None:
        local, remote = _attribute(target, pair[0]), _attribute(related, pair[1])
        if local is not None and remote is not None:
            found = select(remote).where(inner, remote.is_not(None)).correlate(None)
            if not negated:
                return local.in_(found)
            return (
                or_(local.not_in(found), local.is_(None))
                if _nullable(local)
                else local.not_in(found)
            )
    elif relationship.secondary is not None and _is_equality(relationship.primaryjoin):
        local, link = relationship.synchronize_pairs[0]
        local = _attribute(target, local)
        if local is not None and len(relationship.synchronize_pairs) == 1:
            found = (
                select(link)
                .select_from(relationship.secondary)
                .join(related, relationship.secondaryjoin)
                .where(inner)
                .correlate(None)
            )
            return local.not_in(found) if negated else local.in_(found)
    matches = getattr(target, proxy.target_collection).any(inner)
    return ~matches if negated else matches


def _mapper(entity: Any) -> Mapper[Any]:
    return inspect(entity).mapper


def _attribute(entity: Any, column: Any) -> Any:
    """The attribute of a class, or of an alias of it, that maps a table column."""
    try:
        return getattr(entity, _mapper(entity).get_property_by_column(column).key)
    except UnmappedColumnError:
        return None


def _is_equality(join: Any) -> bool:
    return (
        isinstance(join, BinaryExpression)
        and join.operator is operators.eq
        and isinstance(join.left, Column)
        and isinstance(join.right, Column)
    )


def _simple_join(relationship: Any) -> Any:
    """The (local, remote) columns, if equality of the two is the whole join condition."""
    if relationship.secondary is None and _is_equality(relationship.primaryjoin):
        return relationship.local_remote_pairs[0]
    return None


def _nullable(column: Any) -> bool:
    if isinstance(column, QueryableAttribute):
        column = column.property.columns[0]
    return bool(getattr(column, "nullable", True))
