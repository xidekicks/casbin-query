"""Reduce a Casbin model and its policy to one expression about the object.

The subject, the action and every policy value are known before the query runs, so everything
that depends only on them is computed here. What is left mentions nothing but the object, and a
backend can translate it. Anything that has no exact translation raises.
"""

from __future__ import annotations

import ast
import operator
import re
from collections.abc import Callable, Iterable, Sequence
from functools import lru_cache
from typing import Any

import casbin
from casbin import util
from casbin.rbac.default_role_manager import RoleManager

from ._expr import And, Cond, Expr, Not, Or, all_of, any_of, get_attribute, negate
from .errors import UnsupportedPolicyError

_NO_DOMAIN = "\0casbin-query: a domain that no policy names"


class Resource:
    """The object being asked about, or something reached from it. Its value is not known yet."""

    def __init__(self, path: tuple[str, ...] = ()) -> None:
        self.path = path

    def attribute(self, name: str) -> Resource:
        return Resource((*self.path, name))

    def check(self, op: str) -> None:
        """Raise ``UnsupportedPolicyError`` if ``self <op> value`` works for no value at all."""

    def condition(self, op: str, value: Any) -> Expr:
        """Build ``self <op> value``. Raises if it has no exact translation."""
        return Cond(op, self.path, value)

    def truth(self) -> Expr:
        return Cond("truthy", self.path)


COMPARE: dict[type, tuple[str, Callable[[Any, Any], Any]]] = {
    ast.Eq: ("eq", operator.eq),
    ast.NotEq: ("ne", operator.ne),
    ast.Lt: ("lt", operator.lt),
    ast.LtE: ("le", operator.le),
    ast.Gt: ("gt", operator.gt),
    ast.GtE: ("ge", operator.ge),
    ast.In: ("in", lambda a, b: a in b),
    ast.NotIn: ("not in", lambda a, b: a not in b),
}
_MIRROR = {"eq": "eq", "ne": "ne", "lt": "gt", "le": "ge", "gt": "lt", "ge": "le"}
_ARITHMETIC: dict[type, Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
}


@lru_cache(maxsize=4096)
def parse(text: str) -> ast.expr:
    """Parse a matcher after the same rewriting that PyCasbin applies to it."""
    source = text.replace("&&", "and").replace("||", "or")
    source = re.sub(r"!(?!=)", "not ", source)
    try:
        return ast.parse(source.strip(), mode="eval").body
    except SyntaxError as error:
        raise UnsupportedPolicyError(f"invalid expression: {text}") from error


def readable(node: ast.AST) -> str:
    return re.sub(r"\b([rp]\d*)_(?=\w)", r"\1.", ast.unparse(node))


class Evaluator:
    def __init__(self, enforcer: Any, names: dict[str, Any], functions: dict[str, Any]) -> None:
        self.enforcer = enforcer
        self.names = names
        self.functions = functions

    def truth(self, node: ast.expr) -> Expr:
        value = self.value(node)
        if isinstance(value, Resource):
            return value.truth()
        if isinstance(value, bool) or _is_expr(value):
            return value
        raise UnsupportedPolicyError(f"{readable(node)} is {value!r}, not True or False")

    def value(self, node: ast.expr) -> Any:
        method = getattr(self, f"visit_{type(node).__name__}", None)
        if method is None:
            raise UnsupportedPolicyError(f"not supported: {readable(node)}")
        return method(node)

    def known(self, node: ast.expr) -> Any:
        value = self.value(node)
        if isinstance(value, Resource) or _is_expr(value):
            raise UnsupportedPolicyError(f"not supported on the object: {readable(node)}")
        return value

    def visit_Constant(self, node: ast.Constant) -> Any:
        return node.value

    def visit_Name(self, node: ast.Name) -> Any:
        if node.id not in self.names:
            raise UnsupportedPolicyError(f"unknown name: {readable(node)}")
        return self.names[node.id]

    def visit_Tuple(self, node: ast.Tuple | ast.List) -> Any:
        return tuple(self.known(item) for item in node.elts)

    visit_List = visit_Tuple

    def visit_Attribute(self, node: ast.Attribute) -> Any:
        if node.attr.startswith("_"):
            raise UnsupportedPolicyError(f"private attribute: {readable(node)}")
        value = self.value(node.value)
        if isinstance(value, Resource):
            return value.attribute(node.attr)
        return get_attribute(value, node.attr)

    def visit_Subscript(self, node: ast.Subscript) -> Any:
        return self.known(node.value)[self.known(node.slice)]

    def visit_UnaryOp(self, node: ast.UnaryOp) -> Any:
        if isinstance(node.op, ast.Not):
            return negate(self.truth(node.operand))
        if isinstance(node.op, ast.USub):
            return -self.known(node.operand)
        raise UnsupportedPolicyError(f"not supported: {readable(node)}")

    def visit_BinOp(self, node: ast.BinOp) -> Any:
        if type(node.op) not in _ARITHMETIC:
            raise UnsupportedPolicyError(f"not supported: {readable(node)}")
        return _ARITHMETIC[type(node.op)](self.known(node.left), self.known(node.right))

    def visit_BoolOp(self, node: ast.BoolOp) -> Expr:
        decisive = isinstance(node.op, ast.Or)
        parts: list[Expr] = []
        for item in node.values:
            part = self.truth(item)
            if part is decisive:
                return decisive
            parts.append(part)
        return any_of(*parts) if decisive else all_of(*parts)

    def visit_Compare(self, node: ast.Compare) -> Expr:
        left, parts = self.value(node.left), []
        for op, item in zip(node.ops, node.comparators):
            right = self.value(item)
            parts.append(self.compare(op, left, right, node))
            left = right
        return all_of(*parts)

    def compare(self, op: ast.cmpop, left: Any, right: Any, node: ast.expr) -> Expr:
        if type(op) not in COMPARE or _is_expr(left) or _is_expr(right):
            raise UnsupportedPolicyError(f"not supported: {readable(node)}")
        name, function = COMPARE[type(op)]
        if isinstance(left, Resource) and isinstance(right, Resource):
            raise UnsupportedPolicyError(
                f"comparing two attributes of the object: {readable(node)}"
            )
        if name in ("in", "not in"):
            if isinstance(left, Resource):
                # "x in 'abc'" is a substring test in Python, which is not what IN does.
                if isinstance(right, (str, bytes)) or not isinstance(right, Iterable):
                    raise UnsupportedPolicyError(f"not a list of values: {readable(node)}")
                found = left.condition("in", tuple(right))
            elif isinstance(right, Resource):
                found = right.condition("contains", left)
            else:
                return bool(function(left, right))
            return negate(found) if name == "not in" else found
        if isinstance(right, Resource):
            left, right, name = right, left, _MIRROR[name]
        if isinstance(left, Resource):
            return (
                negate(left.condition("eq", right)) if name == "ne" else left.condition(name, right)
            )
        return bool(function(left, right))

    def visit_Call(self, node: ast.Call) -> Any:
        if not isinstance(node.func, ast.Name) or node.keywords:
            raise UnsupportedPolicyError(f"not supported: {readable(node)}")
        name, args = node.func.id, [self.value(item) for item in node.args]
        if name == "eval":
            return self.rule(args[0])
        if name not in self.functions:
            raise UnsupportedPolicyError(f"unknown function: {readable(node)}")
        unknown = [index for index, arg in enumerate(args) if isinstance(arg, Resource)]
        if not unknown:
            return self.functions[name](*args)
        if len(unknown) == 1 and name in self.role_definitions():
            return self.role(name, args, unknown[0], node)
        if unknown == [0] and name == "keyMatch" and self.functions[name] is util.key_match_func:
            prefix, star, _ = args[1].partition("*")
            return args[0].condition("startswith" if star else "eq", prefix)
        raise UnsupportedPolicyError(f"function has no translation: {readable(node)}")

    def rule(self, text: str) -> Expr:
        return self.truth(parse(util.escape_assertion(text)))

    def role_definitions(self) -> Any:
        model = self.enforcer.model
        return model["g"] if "g" in model.keys() else {}

    def role(self, name: str, args: list[Any], index: int, node: ast.expr) -> Expr:
        """``g2(r.obj, p.obj)``: list every value of the unknown argument that has the role."""
        definition = self.role_definitions()[name]
        matching = "domain_matching_func" if index == 2 else "matching_func"
        if _is_custom(getattr(definition.rm, matching, None)):
            raise UnsupportedPolicyError(f"role lookup with a matching function: {readable(node)}")
        resource, holds = args[index], self.functions[name]

        def check(value: Any) -> bool:
            return bool(holds(*args[:index], value, *args[index + 1 :]))

        names = {rule[index] for rule in definition.policy if len(rule) > index}
        if index == 2:
            if check(_NO_DOMAIN):  # the same name on both sides holds in every domain
                return True
            # Casbin turns the domain into a string before it looks it up.
            return resource.condition("str_in", tuple(sorted(filter(check, names))))
        names.add(args[1 - index])
        return resource.condition("in", tuple(sorted(filter(check, names))))


def _is_expr(value: Any) -> bool:
    return isinstance(value, (Cond, And, Or, Not))


def _is_custom(function: Any) -> bool:
    """PyCasbin sets a plain equality test as the matching function of some role managers."""
    return function is not None and function.__module__ != RoleManager.__module__


def role_functions(enforcer: Any) -> dict[str, Any]:
    """The functions a matcher can call, assembled the way ``enforce`` does it."""
    functions = dict(enforcer.fm.get_functions())
    if "g" in enforcer.model.keys():
        for key, definition in enforcer.model["g"].items():
            if len(enforcer.rm_map) != 0:
                functions[key] = util.generate_g_function(definition.rm)
            if len(getattr(enforcer, "cond_rm_map", ())) != 0:
                functions[key] = util.generate_conditional_g_function(definition.cond_rm)
    return functions


def effect_of(enforcer: Any) -> str:
    return re.sub(r"\s", "", enforcer.model["e"]["e"].value)


ALLOW_OVERRIDE = "some(where(p_eft==allow))"
DENY_OVERRIDE = "!some(where(p_eft==deny))"
ALLOW_AND_DENY = f"{ALLOW_OVERRIDE}&&{DENY_OVERRIDE}"
PRIORITY = ("priority(p_eft)||deny", "subjectPriority(p_eft)||deny")
EFFECTS = (ALLOW_OVERRIDE, DENY_OVERRIDE, ALLOW_AND_DENY, *PRIORITY)


def plan(enforcer: Any, request: Sequence[Any], index: int, resource: Resource) -> Expr:
    """Answer ``enforce(*request)`` for every object at once. ``index`` is where the object goes."""
    if isinstance(enforcer, casbin.SyncedEnforcer):
        with enforcer._rl:
            return plan(enforcer._e, request, index, resource)
    if not enforcer.enabled:
        return True
    model = enforcer.model
    tokens = model["r"]["r"].tokens
    if len(tokens) != len(request):
        expected = ", ".join(token[2:] for token in tokens)
        raise TypeError(f"the model expects ({expected}), got {len(request)} values")
    names = dict(zip(tokens, request))
    names[tokens[index]] = resource
    functions = role_functions(enforcer)
    text, columns, policies = model["m"]["m"].value, model["p"]["p"].tokens, model["p"]["p"].policy
    matcher, effect = parse(text), effect_of(enforcer)
    if effect not in EFFECTS:
        raise UnsupportedPolicyError(f"policy effect: {model['e']['e'].value}")
    if not policies:
        if util.has_eval(text):  # enforce() raises here. An empty policy grants nothing.
            return False
        found = Evaluator(enforcer, {**names, **dict.fromkeys(columns, "")}, functions).truth(
            matcher
        )
        return combine(effect, [("allow", found)])
    rules: list[tuple[str, Expr]] = []
    for policy in policies:
        if len(policy) != len(columns):
            raise UnsupportedPolicyError(f"expected {len(columns)} values in the policy {policy}")
        values = dict(zip(columns, policy))
        kind = values.get("p_eft", "allow")
        if kind in ("allow", "deny"):
            found = Evaluator(enforcer, {**names, **values}, functions).truth(matcher)
            if found is not False:
                rules.append((kind, found))
    return combine(effect, rules)


def combine(effect: str, rules: list[tuple[str, Expr]]) -> Expr:
    if effect in PRIORITY:  # the first rule that matches decides
        result: Expr = False
        for kind, found in reversed(rules):
            result = any_of(found, result) if kind == "allow" else all_of(negate(found), result)
        return result
    allowed = any_of(*(found for kind, found in rules if kind == "allow"))
    denied = any_of(*(found for kind, found in rules if kind == "deny"))
    if effect == ALLOW_OVERRIDE:
        return allowed
    if effect == DENY_OVERRIDE:
        return negate(denied)
    return all_of(allowed, negate(denied))
