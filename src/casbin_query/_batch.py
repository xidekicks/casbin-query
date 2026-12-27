from __future__ import annotations

from typing import Any

from ._expr import evaluate
from ._planner import Resource, plan
from .errors import UnsupportedPolicyError


def batch_enforce(enforcer: Any, *request: Any) -> list[bool]:
    """Check many objects at once, for example to show an edit button on each row of a page.

    Takes the arguments of ``enforcer.enforce`` with a list in the place of the object::

        batch_enforce(enforcer, user, posts, "update")  # [True, False, True]

    ``enforcer.batch_enforce`` takes a list of whole requests and evaluates the policy for each.
    Here the policy is read once and reused for every object. A policy that has no plan, such as one
    with a custom function, falls back to calling ``enforcer.enforce`` for each object. Where
    ``enforce`` would raise because a value is missing, the answer is ``False``.
    """
    places = [index for index, value in enumerate(request) if isinstance(value, (list, tuple))]
    if len(places) != 1:
        raise TypeError("pass exactly one list, in the place of the object")
    index = places[0]
    objects = request[index]
    if not objects:
        return []
    try:
        expr = plan(enforcer, request, index, Resource())
    except UnsupportedPolicyError:
        return [enforcer.enforce(*request[:index], item, *request[index + 1 :]) for item in objects]
    return [evaluate(expr, item) is True for item in objects]
