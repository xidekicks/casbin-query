from __future__ import annotations

from typing import Any

import casbin

ALLOW = "some(where (p.eft == allow))"
DENY = "!some(where (p.eft == deny))"
BOTH = f"{ALLOW} && {DENY}"
PRIORITY = "priority(p.eft) || deny"


class User:
    def __init__(self, id: int = 1, name: str = "alice", **extra: Any) -> None:
        self.id, self.name = id, name
        self.__dict__.update(extra)


def enforcer(
    matcher: str,
    policies: list[tuple[str, ...]] = (),
    *,
    request: str = "sub, obj, act",
    policy: str = "sub, obj, act",
    roles: dict[str, str] | None = None,
    effect: str = ALLOW,
    groups: list[tuple[str, ...]] = (),
    kind: type = casbin.Enforcer,
) -> Any:
    sections = [f"[request_definition]\nr = {request}", f"[policy_definition]\np = {policy}"]
    if roles:
        names = "\n".join(f"{name} = {value}" for name, value in roles.items())
        sections.append(f"[role_definition]\n{names}")
    sections += [f"[policy_effect]\ne = {effect}", f"[matchers]\nm = {matcher}"]
    model = casbin.Model()
    model.load_model_from_text("\n".join(sections))
    made = kind(model)
    for rule in dict.fromkeys(policies):
        made.add_policy(*rule)
    for name, *rule in dict.fromkeys(groups):
        made.add_named_grouping_policy(name, *rule)
    return made


def with_rule(rule: str, effect: str = ALLOW) -> Any:
    """An enforcer whose only policy is one condition on the object."""
    return enforcer(
        "r.act == p.act && eval(p.rule)", [(rule, "read")], policy="rule, act", effect=effect
    )
