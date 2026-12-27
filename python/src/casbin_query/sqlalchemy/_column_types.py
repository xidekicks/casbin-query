from __future__ import annotations

import datetime
import math
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, ClassVar
from uuid import UUID

from sqlalchemy import types as sqltypes

from ..errors import UnsupportedPolicyError

_NUMBERS = (int, float, Decimal)
_CONVERSION_HOOKS = (
    "bind_expression",
    "bind_processor",
    "column_expression",
    "process_bind_param",
    "process_result_value",
    "result_processor",
)


@dataclass(frozen=True)
class ColumnType:
    column: str
    python_type: type

    is_ordered: ClassVar[bool] = False
    is_text: ClassVar[bool] = False
    is_boolean: ClassVar[bool] = False

    def values_equal_to(self, value: Any) -> list[Any]:
        return [value] if isinstance(value, self.python_type) else []

    def values_written_as(self, text: str) -> list[Any]:
        raise UnsupportedPolicyError(f"{self.column} cannot be looked up as text")

    def boundary(self, operator: str, value: Any) -> tuple[str, Any]:
        match self.values_equal_to(value):
            case [boundary]:
                return operator, boundary
        raise UnsupportedPolicyError(f"{self.column} cannot be ordered against {value!r}")


class TextType(ColumnType):
    is_text = True

    def values_written_as(self, text: str) -> list[Any]:
        return [text]


class OrderedType(ColumnType):
    is_ordered = True


class DateType(OrderedType):
    def values_equal_to(self, value: Any) -> list[Any]:
        return [] if isinstance(value, datetime.datetime) else super().values_equal_to(value)


class NumberType(OrderedType):
    def values_equal_to(self, value: Any) -> list[Any]:
        if not isinstance(value, _NUMBERS):
            return []
        try:
            converted = self.python_type(value)
        except (ValueError, ArithmeticError):
            return []
        return [converted] if converted == value else []


class IntegerType(NumberType):
    def values_written_as(self, text: str) -> list[Any]:
        return _parse_exactly(int, text)

    def boundary(self, operator: str, value: Any) -> tuple[str, Any]:
        if _is_between_integers(value):
            return (">" if operator in (">", ">=") else "<="), math.floor(value)
        return super().boundary(operator, value)


class BooleanType(NumberType):
    is_ordered = False
    is_boolean = True


class UuidType(ColumnType):
    def values_written_as(self, text: str) -> list[Any]:
        return _parse_exactly(UUID, text)


@dataclass(frozen=True)
class ChoiceType(ColumnType):
    choices: tuple[Any, ...]

    def values_equal_to(self, value: Any) -> list[Any]:
        return [choice for choice in self.choices if choice == value][:1]


_TYPES: dict[type, type[ColumnType]] = {
    bool: BooleanType,
    bytes: ColumnType,
    datetime.date: DateType,
    datetime.datetime: OrderedType,
    datetime.time: OrderedType,
    datetime.timedelta: OrderedType,
    Decimal: NumberType,
    float: NumberType,
    int: IntegerType,
    str: TextType,
    UUID: UuidType,
}


def column_type_of(column: Any) -> ColumnType:
    name, sql_type = str(column), column.type
    if isinstance(sql_type, sqltypes.TypeDecorator):
        if _converts_values(sql_type):
            raise UnsupportedPolicyError(f"{name} converts its values ({sql_type!r})")
        sql_type = sql_type.impl_instance
    if isinstance(sql_type, sqltypes.Enum):
        return ChoiceType(name, object, tuple(sql_type.enum_class or sql_type.enums))
    python_type = _python_type_of(sql_type)
    if python_type not in _TYPES:
        raise UnsupportedPolicyError(f"{name} has the type {sql_type!r}")
    return _TYPES[python_type](name, python_type)


def _converts_values(decorator: sqltypes.TypeDecorator[Any]) -> bool:
    return any(
        getattr(type(decorator), hook) is not getattr(sqltypes.TypeDecorator, hook)
        for hook in _CONVERSION_HOOKS
    )


def _python_type_of(sql_type: Any) -> type | None:
    try:
        return sql_type.python_type
    except NotImplementedError:
        return None


def _is_between_integers(value: Any) -> bool:
    return isinstance(value, _NUMBERS) and math.isfinite(value) and value != math.floor(value)


def _parse_exactly(parse: Callable[[str], Any], text: str) -> list[Any]:
    try:
        parsed = parse(text)
    except ValueError:
        return []
    return [parsed] if str(parsed) == text else []
