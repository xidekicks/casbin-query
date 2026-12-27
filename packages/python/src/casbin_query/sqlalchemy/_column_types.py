from __future__ import annotations

import datetime
import math
from collections.abc import Callable
from dataclasses import dataclass
from decimal import ROUND_FLOOR, Decimal
from typing import Any, ClassVar
from uuid import UUID

from sqlalchemy import types as sqltypes

from .._errors import UnsupportedPolicyError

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

    def find_equal_values(self, value: Any) -> list[Any]:
        return [value] if isinstance(value, self.python_type) else []

    def parse_text(self, text: str) -> list[Any]:
        raise UnsupportedPolicyError(f"{self.column} cannot be looked up as text")

    def find_boundary(self, operator: str, value: Any) -> tuple[str, Any]:
        match self.find_equal_values(value):
            case [boundary]:
                return operator, boundary
        raise UnsupportedPolicyError(f"{self.column} cannot be ordered against {value!r}")


class TextType(ColumnType):
    is_text = True

    def parse_text(self, text: str) -> list[Any]:
        return [text]


class OrderedType(ColumnType):
    is_ordered = True


class DateType(OrderedType):
    def find_equal_values(self, value: Any) -> list[Any]:
        return [] if isinstance(value, datetime.datetime) else super().find_equal_values(value)


@dataclass(frozen=True)
class MomentType(OrderedType):
    has_time_zone: bool

    def find_equal_values(self, value: Any) -> list[Any]:
        is_moment = isinstance(value, datetime.datetime)
        if is_moment and (value.utcoffset() is not None) == self.has_time_zone:
            return [value]
        return []


class NumberType(OrderedType):
    def find_equal_values(self, value: Any) -> list[Any]:
        if not isinstance(value, _NUMBERS):
            return []
        try:
            converted = self.python_type(value)
        except (ValueError, ArithmeticError):
            return []
        return [converted] if converted == value else []


class IntegerType(NumberType):
    def parse_text(self, text: str) -> list[Any]:
        return _parse_exactly(int, text)

    def find_boundary(self, operator: str, value: Any) -> tuple[str, Any]:
        if _is_finite_number(value) and value != math.floor(value):
            return _exclude_values_up_to(math.floor(value), operator)
        return super().find_boundary(operator, value)


@dataclass(frozen=True)
class DecimalType(NumberType):
    scale: int

    def find_equal_values(self, value: Any) -> list[Any]:
        return [exact for exact in super().find_equal_values(value) if exact == self._floor(exact)]

    def find_boundary(self, operator: str, value: Any) -> tuple[str, Any]:
        if _is_finite_number(value) and Decimal(value) != self._floor(Decimal(value)):
            return _exclude_values_up_to(self._floor(Decimal(value)), operator)
        return super().find_boundary(operator, value)

    def _floor(self, value: Decimal) -> Decimal:
        return value.quantize(Decimal(1).scaleb(-self.scale), rounding=ROUND_FLOOR)


class BooleanType(NumberType):
    is_ordered = False
    is_boolean = True


class UuidType(ColumnType):
    def parse_text(self, text: str) -> list[Any]:
        return _parse_exactly(UUID, text)


@dataclass(frozen=True)
class ChoiceType(ColumnType):
    choices: tuple[Any, ...]

    def find_equal_values(self, value: Any) -> list[Any]:
        return [choice for choice in self.choices if choice == value][:1]


_COLUMN_TYPES: dict[type, type[ColumnType]] = {
    bool: BooleanType,
    bytes: ColumnType,
    datetime.date: DateType,
    datetime.time: OrderedType,
    datetime.timedelta: OrderedType,
    Decimal: NumberType,
    float: NumberType,
    int: IntegerType,
    str: TextType,
    UUID: UuidType,
}


def get_column_type(column: Any) -> ColumnType:
    name, sql_type = str(column), column.type
    if isinstance(sql_type, sqltypes.TypeDecorator):
        if _converts_values(sql_type):
            raise UnsupportedPolicyError(f"{name} converts its values ({sql_type!r})")
        sql_type = sql_type.impl_instance
    if isinstance(sql_type, sqltypes.Enum):
        return ChoiceType(name, object, tuple(sql_type.enum_class or sql_type.enums))
    if isinstance(sql_type, sqltypes.DateTime) and getattr(sql_type, "precision", None) is None:
        return MomentType(name, datetime.datetime, sql_type.timezone)
    if isinstance(sql_type, sqltypes.Numeric) and sql_type.asdecimal and sql_type.scale is not None:
        return DecimalType(name, Decimal, sql_type.scale)
    python_type = _get_python_type(sql_type)
    if python_type not in _COLUMN_TYPES:
        raise UnsupportedPolicyError(f"{name} has the type {sql_type!r}")
    return _COLUMN_TYPES[python_type](name, python_type)


def _converts_values(decorator: sqltypes.TypeDecorator[Any]) -> bool:
    return any(
        getattr(type(decorator), hook) is not getattr(sqltypes.TypeDecorator, hook)
        for hook in _CONVERSION_HOOKS
    )


def _get_python_type(sql_type: Any) -> type | None:
    try:
        return sql_type.python_type
    except NotImplementedError:
        return None


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, _NUMBERS) and math.isfinite(value)


def _exclude_values_up_to(boundary: Any, operator: str) -> tuple[str, Any]:
    return (">" if operator in (">", ">=") else "<="), boundary


def _parse_exactly(parse: Callable[[str], Any], text: str) -> list[Any]:
    try:
        parsed = parse(text)
    except ValueError:
        return []
    return [parsed] if str(parsed) == text else []
