"""A FastAPI dependency that filters lists for the current user."""

from __future__ import annotations

__all__ = ["get_filter_for_current_user"]

from collections.abc import Callable
from typing import Any

from fastapi import Depends
from sqlalchemy import ColumnElement

from .sqlalchemy import get_filter_for_user


def get_filter_for_current_user(
    enforcer: Any, get_user: Callable[..., Any], *request: Any
) -> Callable[..., ColumnElement[bool]]:
    """Make a dependency that returns the filter for the current user::

        can_read = get_filter_for_current_user(enforcer, get_current_user, Post, "read")

        @app.get("/posts")
        def list_posts(db: Database, readable: ColumnElement[bool] = Depends(can_read)):
            return db.scalars(select(Post).where(readable)).all()

    ``get_user`` is your own dependency for the current user. The rest is what follows the user in
    ``enforcer.enforce``, with the mapped class in the place of the object.
    """

    def dependency(user: Any = Depends(get_user)) -> ColumnElement[bool]:
        return get_filter_for_user(enforcer, user, *request)

    return dependency
