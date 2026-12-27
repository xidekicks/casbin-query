from __future__ import annotations

import datetime
import math
from collections.abc import Callable
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import UUID

from ._errors import UnsupportedPolicyError
from ._expression import And, Condition, Expression, Or

_LARGEST_EXACT_NUMBER = 2**53 - 1


def serialize(expression: Expression, rename: Callable[[str], str]) -> Any:
    match expression:
        case bool():
            return expression
        case And(parts):
            return ["and", *(serialize(part, rename) for part in parts)]
        case Or(parts):
            return ["or", *(serialize(part, rename) for part in parts)]
        case Condition(path, operator, value):
            return [operator, ".".join(map(rename, path)), _serialize_value(value)]


def _serialize_value(value: Any) -> Any:
    match value:
        case Enum():
            return _serialize_value(value.value)
        case None | bool() | str():
            return value
        case int() | float() if math.isfinite(value) and abs(value) <= _LARGEST_EXACT_NUMBER:
            return value
        case UUID():
            return str(value)
        case datetime.date():
            return {"moment": value.isoformat()}
        case Decimal() if value.is_finite():
            return {"decimal": format(value, "f")}
        case tuple():
            return [_serialize_value(item) for item in value]
    raise UnsupportedPolicyError(f"{value!r} cannot be compared in a browser")
