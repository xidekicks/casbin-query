from __future__ import annotations

from collections.abc import Iterable
from typing import Any, NoReturn

from sqlalchemy import inspect
from sqlalchemy.ext.associationproxy import AssociationProxy

from .._errors import UnsupportedPolicyError
from .._evaluate import ORDERINGS
from .._expression import Condition, Expression, Path, any_of
from .._row import RowValue
from ._column_types import get_column_type


class RelatedRow(RowValue):
    def __init__(self, entity: Any, path: Path = ()) -> None:
        super().__init__(path)
        self.entity = entity
        self.mapper = inspect(entity).mapper
        self.class_name = self.mapper.class_.__name__

    def get_attribute(self, name: str) -> RowValue:
        path = (*self.path, name)
        if name in self.mapper.column_attrs:
            return ColumnValue(getattr(self.entity, name), path)
        if name in self.mapper.relationships:
            relationship = self.mapper.relationships[name]
            if not relationship.uselist:
                return RelatedRow(relationship.mapper.class_, path)
            raise UnsupportedPolicyError(
                f"{self.class_name}.{name} is a list of objects. "
                "Compare one of its columns through an association_proxy"
            )
        if isinstance(self.mapper.all_orm_descriptors.get(name), AssociationProxy):
            return self._get_proxied_values(name, path)
        raise UnsupportedPolicyError(f"{self.class_name} has no column {name!r}")

    def compare(self, operator: str, value: Any) -> Expression:
        self._refuse_as_value()

    def to_condition(self) -> Expression:
        self._refuse_as_value()

    def require_support_for(self, operator: str) -> None:
        self._refuse_as_value()

    def _get_proxied_values(self, name: str, path: Path) -> RowValue:
        proxy = getattr(self.entity, name)
        relationship = self.mapper.relationships.get(proxy.target_collection)
        if relationship is None or proxy.value_attr not in relationship.mapper.column_attrs:
            raise UnsupportedPolicyError(f"{self.class_name}.{name} is not a column")
        if not relationship.uselist:
            direct = f"{proxy.target_collection}.{proxy.value_attr}"
            raise UnsupportedPolicyError(f"write {direct} instead of the proxy {name}")
        return ColumnValueList(getattr(relationship.mapper.class_, proxy.value_attr), path)

    def _refuse_as_value(self) -> NoReturn:
        name = ".".join(self.path) or "the object"
        raise UnsupportedPolicyError(
            f"{name} is a {self.class_name}. "
            "Compare one of its columns, or pass a column in the place of the object"
        )


class ColumnValue(RowValue):
    def __init__(self, column: Any, path: Path = ()) -> None:
        super().__init__(path)
        self.type = get_column_type(column)
        self.name = self.type.column

    def get_attribute(self, name: str) -> RowValue:
        raise UnsupportedPolicyError(f"{self.name} is a column and has no attribute {name!r}")

    def compare(self, operator: str, value: Any) -> Expression:
        self.require_support_for(operator)
        match operator:
            case "==":
                return self._match_any([value])
            case "in":
                return self._match_any(value)
            case "as text in":
                written = [match for text in value for match in self.type.parse_text(text)]
                return self._match_any(written)
            case "startswith":
                return Condition(self.path, operator, value)
            case _:
                return Condition(self.path, *self.type.find_boundary(operator, value))

    def to_condition(self) -> Expression:
        if not self.type.is_boolean:
            raise UnsupportedPolicyError(f"{self.name} is not a boolean column. Compare it instead")
        return Condition(self.path, "==", True)

    def require_support_for(self, operator: str) -> None:
        if operator == "contains":
            raise UnsupportedPolicyError(f"{self.name} is one value, not a list")
        if operator == "startswith" and not self.type.is_text:
            raise UnsupportedPolicyError(f"{self.name} is not a string column")
        if operator in ORDERINGS and not self.type.is_ordered:
            raise UnsupportedPolicyError(
                f"{self.name} may be ordered differently in Python and in the database"
            )

    def _match_any(self, values: Iterable[Any]) -> Expression:
        return any_of(
            *(
                Condition(self.path, "==", stored)
                for value in values
                for stored in self._convert_to_stored(value)
            )
        )

    def _convert_to_stored(self, value: Any) -> list[Any]:
        return [None] if value is None else self.type.find_equal_values(value)


class ColumnValueList(ColumnValue):
    def compare(self, operator: str, value: Any) -> Expression:
        self.require_support_for(operator)
        return any_of(
            *(Condition(self.path, operator, item) for item in self._convert_to_stored(value))
        )

    def to_condition(self) -> Expression:
        raise self._make_list_error()

    def require_support_for(self, operator: str) -> None:
        if operator != "contains":
            raise self._make_list_error()

    def _make_list_error(self) -> UnsupportedPolicyError:
        return UnsupportedPolicyError(f"{'.'.join(self.path)} is a list. Use 'value in list'")
