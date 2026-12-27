from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from functools import cached_property
from typing import Any, TypeAlias

import casbin
from casbin import util

from ._errors import UnsupportedPolicyError
from ._expression import Expression, all_of, any_of, negate
from ._matcher import MatcherEvaluator, parse
from ._row import RowValue

Matches: TypeAlias = list[tuple[str, Expression]]


def _combine_conditions(matches: Matches, effect: str) -> Expression:
    return any_of(*(condition for found, condition in matches if found == effect))


def _allow_override(matches: Matches) -> Expression:
    return _combine_conditions(matches, "allow")


def _deny_override(matches: Matches) -> Expression:
    return negate(_combine_conditions(matches, "deny"))


def _allow_and_deny(matches: Matches) -> Expression:
    return all_of(_allow_override(matches), _deny_override(matches))


def _use_first_match(matches: Matches) -> Expression:
    decision: Expression = False
    for effect, condition in reversed(matches):
        if effect == "allow":
            decision = any_of(condition, decision)
        else:
            decision = all_of(negate(condition), decision)
    return decision


_EFFECTS: dict[str, Callable[[Matches], Expression]] = {
    "some(where(p_eft==allow))": _allow_override,
    "!some(where(p_eft==deny))": _deny_override,
    "some(where(p_eft==allow))&&!some(where(p_eft==deny))": _allow_and_deny,
    "priority(p_eft)||deny": _use_first_match,
    "subjectPriority(p_eft)||deny": _use_first_match,
}


class Policy:
    def __init__(self, enforcer: Any) -> None:
        self._enforcer = enforcer
        self._model = enforcer.model
        self.request_names: list[str] = self._model["r"]["r"].tokens
        self.rule_names: list[str] = self._model["p"]["p"].tokens
        self.rules: list[list[str]] = self._model["p"]["p"].policy
        self.matcher: str = self._model["m"]["m"].value

    @property
    def needs_rules(self) -> bool:
        return bool(util.has_eval(self.matcher))

    @property
    def combine_matches(self) -> Callable[[Matches], Expression]:
        effect = self._model["e"]["e"].value
        try:
            return _EFFECTS[re.sub(r"\s", "", effect)]
        except KeyError:
            raise UnsupportedPolicyError(f"policy effect: {effect}") from None

    @cached_property
    def role_definitions(self) -> dict[str, Any]:
        return dict(self._model["g"].items()) if "g" in self._model.keys() else {}

    @cached_property
    def functions(self) -> dict[str, Callable[..., Any]]:
        functions = dict(self._enforcer.fm.get_functions())
        for name, definition in self.role_definitions.items():
            if self._enforcer.rm_map:
                functions[name] = util.generate_g_function(definition.rm)
            if getattr(self._enforcer, "cond_rm_map", None):
                functions[name] = util.generate_conditional_g_function(definition.cond_rm)
        return functions

    def bind_rule(self, rule: Sequence[Any]) -> dict[str, Any]:
        if len(rule) != len(self.rule_names):
            raise UnsupportedPolicyError(f"expected {len(self.rule_names)} values in {rule}")
        return dict(zip(self.rule_names, rule))

    def evaluate_matcher(
        self, names: dict[str, Any], evaluator: type[MatcherEvaluator] = MatcherEvaluator
    ) -> Expression:
        found = evaluator(names, self.functions, self.role_definitions)
        return found.evaluate_condition(parse(self.matcher))


@contextmanager
def read_locked(enforcer: Any) -> Iterator[Any]:
    if isinstance(enforcer, casbin.SyncedEnforcer):
        with enforcer._rl:
            yield enforcer._e
    else:
        yield enforcer


def find_allowed_rows(
    enforcer: Any, request: Sequence[Any], position: int, row: RowValue
) -> Expression:
    with read_locked(enforcer) as enforcer:
        if not enforcer.enabled:
            return True
        policy = Policy(enforcer)
        requested = _bind_request(policy, request)
        requested[policy.request_names[position]] = row
        return policy.combine_matches(_collect_matches(policy, requested))


def _bind_request(policy: Policy, request: Sequence[Any]) -> dict[str, Any]:
    if len(request) != len(policy.request_names):
        expected = ", ".join(name.removeprefix("r_") for name in policy.request_names)
        raise TypeError(f"the model expects ({expected}), got {len(request)} values")
    return dict(zip(policy.request_names, request))


def _collect_matches(policy: Policy, requested: dict[str, Any]) -> Matches:
    if not policy.rules:
        return _collect_matches_without_rules(policy, requested)
    matches = []
    for rule in policy.rules:
        values = policy.bind_rule(rule)
        effect = values.get("p_eft", "allow")
        if effect in ("allow", "deny"):
            matches.append((effect, policy.evaluate_matcher(requested | values)))
    return matches


def _collect_matches_without_rules(policy: Policy, requested: dict[str, Any]) -> Matches:
    if policy.needs_rules:
        return [("deny", True)]
    empty_rule = dict.fromkeys(policy.rule_names, "")
    return [("allow", policy.evaluate_matcher(requested | empty_rule))]
