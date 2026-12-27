"""Check a policy when no request is known yet."""

from __future__ import annotations

import ast
from collections.abc import Sequence
from typing import Any

import casbin

from ._expr import Expr, all_of
from ._planner import (
    COMPARE,
    EFFECTS,
    Evaluator,
    Resource,
    effect_of,
    parse,
    readable,
    role_functions,
)
from .errors import UnsupportedPolicyError


class _Later:
    """A value that only a request can provide."""

    def __repr__(self) -> str:
        return "a value from the request"


LATER = _Later()


class _Validator(Evaluator):
    """Visits every branch, because any of them may matter for some user."""

    def truth(self, node: ast.expr) -> Expr:
        value = self.value(node)
        return True if value is LATER else super().truth(node)

    def visit_BoolOp(self, node: ast.BoolOp) -> Any:
        for item in node.values:
            self.truth(item)
        return LATER

    def visit_UnaryOp(self, node: ast.UnaryOp) -> Any:
        if self.value(node.operand) is LATER:
            return LATER
        return super().visit_UnaryOp(node)

    def visit_BinOp(self, node: ast.BinOp) -> Any:
        if LATER in (self.known(node.left), self.known(node.right)):
            return LATER
        return super().visit_BinOp(node)

    def visit_Attribute(self, node: ast.Attribute) -> Any:
        return LATER if self.value(node.value) is LATER else super().visit_Attribute(node)

    def visit_Subscript(self, node: ast.Subscript) -> Any:
        return LATER if self.known(node.value) is LATER else super().visit_Subscript(node)

    def compare(self, op: ast.cmpop, left: Any, right: Any, node: ast.expr) -> Any:
        if left is LATER or right is LATER:
            for side in (left, right):
                if isinstance(side, Resource):
                    name = COMPARE[type(op)][0] if type(op) in COMPARE else "?"
                    if name in ("in", "not in"):
                        name = "in" if side is left else "contains"
                    side.check(name)
            return LATER
        found = super().compare(op, left, right, node)
        if isinstance(found, bool) and (isinstance(left, Resource) or isinstance(right, Resource)):
            raise UnsupportedPolicyError(f"the types never match: {readable(node)}")
        return found

    def visit_Compare(self, node: ast.Compare) -> Any:
        left, parts = self.value(node.left), []
        for op, item in zip(node.ops, node.comparators):
            right = self.value(item)
            parts.append(self.compare(op, left, right, node))
            left = right
        return LATER if LATER in parts else all_of(*parts)

    def visit_Call(self, node: ast.Call) -> Any:
        args = [self.value(item) for item in node.args]
        if LATER not in args:
            return super().visit_Call(node)
        name = node.func.id if isinstance(node.func, ast.Name) else ""
        if name not in self.functions and name != "eval":
            raise UnsupportedPolicyError(f"unknown function: {readable(node)}")
        if any(isinstance(arg, Resource) for arg in args) and not (
            name in self.role_definitions()
            or (name == "keyMatch" and isinstance(args[0], Resource))
        ):
            raise UnsupportedPolicyError(f"function has no translation: {readable(node)}")
        return LATER


def validate(enforcer: Any, resources: Sequence[Resource], object_name: str) -> None:
    if isinstance(enforcer, casbin.SyncedEnforcer):
        with enforcer._rl:
            return validate(enforcer._e, resources, object_name)
    model = enforcer.model
    token = f"r_{object_name}"
    if token not in model["r"]["r"].tokens:
        raise TypeError(f"the model's request has no {object_name!r}. Pass object_name")
    problems = []
    if effect_of(enforcer) not in EFFECTS:
        problems.append(f"policy effect: {model['e']['e'].value}")
    functions = role_functions(enforcer)
    columns, policies = model["p"]["p"].tokens, model["p"]["p"].policy
    for policy in policies or [[LATER] * len(columns)]:
        label = ", ".join(map(str, policy)) if policies else "matcher"
        if len(policy) != len(columns):
            problems.append(f"[{label}] expected {len(columns)} values")
            continue
        found = []
        for resource in resources:
            names: dict[str, Any] = dict.fromkeys(model["r"]["r"].tokens, LATER)
            names.update(zip(columns, policy))
            names[token] = resource
            try:
                _Validator(enforcer, names, functions).truth(parse(model["m"]["m"].value))
            except Exception as error:  # a rule can fail in any way that Python code can
                found.append(str(error))
            else:
                break
        else:
            problems.append(f"[{label}] {'; '.join(dict.fromkeys(found))}")
    if problems:
        raise UnsupportedPolicyError("\n  ".join(["the policy has problems:", *problems]))
