from __future__ import annotations

from typing import Any

from ._errors import UnsupportedPolicyError
from ._evaluate import evaluate
from ._policy import find_allowed_rows
from ._row import RowValue


def batch_enforce(enforcer: Any, *request: Any) -> list[bool]:
    """Check many loaded objects at once.

    Takes the arguments of ``enforcer.enforce`` with a list in the place of the object::

        batch_enforce(enforcer, user, posts, "update")  # [True, False, True]

    The policy is read once for the whole list. Where ``enforce`` would raise because a value is
    missing, the answer is ``False``.
    """
    positions = [index for index, value in enumerate(request) if isinstance(value, (list, tuple))]
    if len(positions) != 1:
        raise TypeError("pass exactly one list, in the place of the object")
    [position] = positions
    objects = request[position]
    try:
        allowed = find_allowed_rows(enforcer, request, position, RowValue())
    except UnsupportedPolicyError:
        before, after = request[:position], request[position + 1 :]
        return [enforcer.enforce(*before, obj, *after) for obj in objects]
    return [evaluate(allowed, obj) is True for obj in objects]
