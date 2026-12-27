from __future__ import annotations

from typing import Any

from ._expression import Condition, Expression, Path


class RowValue:
    def __init__(self, path: Path = ()) -> None:
        self.path = path

    def get_attribute(self, name: str) -> RowValue:
        return RowValue((*self.path, name))

    def compare(self, operator: str, value: Any) -> Expression:
        return Condition(self.path, operator, value)

    def to_condition(self) -> Expression:
        return Condition(self.path, "truthy")

    def require_support_for(self, operator: str) -> None:
        pass
