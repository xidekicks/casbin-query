from __future__ import annotations

from collections.abc import Callable
from typing import Any

from casbin.rbac.default_role_manager import RoleManager

from ._expression import Expression
from .errors import UnsupportedPolicyError

SUBJECT, ROLE, DOMAIN = 0, 1, 2
_DOMAIN_NOBODY_NAMED = "\0a domain that no policy names"


def rows_with_role(
    definition: Any, has_role: Callable[..., bool], arguments: list[Any], position: int
) -> Expression:
    row_value = arguments[position]

    def is_accepted(candidate: Any) -> bool:
        return has_role(*arguments[:position], candidate, *arguments[position + 1 :])

    named_in_rules = dict.fromkeys(
        rule[position] for rule in definition.policy if len(rule) > position
    )
    if position == DOMAIN:
        if is_accepted(_DOMAIN_NOBODY_NAMED):
            return True
        return row_value.compare("as text in", tuple(filter(is_accepted, named_in_rules)))
    same_as_other_side = arguments[SUBJECT if position == ROLE else ROLE]
    candidates = {**named_in_rules, same_as_other_side: None}
    return row_value.compare("in", tuple(filter(is_accepted, candidates)))


def require_exact_names(definition: Any, position: int) -> None:
    attribute = "domain_matching_func" if position == DOMAIN else "matching_func"
    matching = getattr(definition.rm, attribute, None)
    if matching is not None and not _is_built_in(matching):
        raise UnsupportedPolicyError("roles with a matching function cannot be listed")


def _is_built_in(matching: Callable[..., bool]) -> bool:
    return matching.__module__ == RoleManager.__module__
