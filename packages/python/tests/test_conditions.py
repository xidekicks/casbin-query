from __future__ import annotations

import json
import os
import random
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from casbin_query import UnsupportedPolicyError
from casbin_query.sqlalchemy import get_conditions_for_user, get_filter_for_user
from pydantic.alias_generators import to_camel
from sqlalchemy import select

from .conftest import NOON
from .models import Kind, Post, Team
from .support import User, enforcer, with_rule
from .test_same_answer import MODELS

SHARED_CASES = Path(__file__).parents[2] / "typescript" / "tests" / "cases.json"
ALICE = User()


def test_conditions_are_json_by_type_and_action():
    made = enforcer(
        "g(r.sub.name, p.role) && r.act == p.act && eval(p.rule)",
        [
            ("member", "r.obj.author_id == r.sub.id", "update"),
            ("member", "r.obj.team.owner_id in (1, 2)", "update"),
            ("member", "True", "create"),
        ],
        policy="role, rule, act",
        roles={"g": "_, _"},
        groups=[("g", "alice", "member")],
    )
    assert get_conditions_for_user(made, ALICE, [Post], ["create", "update", "delete"]) == {
        "Post": {
            "create": True,
            "update": ["or", ["==", "author_id", 1], ["in", "team.owner_id", [1, 2]]],
            "delete": False,
        }
    }


def test_an_object_named_by_a_column():
    made = enforcer("r.sub == p.sub && keyMatch(r.obj, p.obj)", [("alice", "/a/*", "read")])
    assert get_conditions_for_user(made, "alice", [Post.path], ["read"]) == {
        "Post": {"read": ["startswith", "path", "/a/"]}
    }


def test_values_become_what_an_api_sends():
    post = User(kind=Kind.note)
    assert get_conditions_for_user(
        with_rule("r.obj.kind == r.sub.kind"), post, [Post], ["read"]
    ) == {"Post": {"read": ["==", "kind", "note"]}}


def test_dates_and_decimals_are_marked_because_json_has_neither():
    user = User(now=NOON, today=NOON.date(), budget=Decimal("19.90"))
    made = with_rule(
        "r.obj.due > r.sub.now && r.obj.day == r.sub.today && r.obj.price < r.sub.budget"
    )
    assert get_conditions_for_user(made, user, [Post], ["read"]) == {
        "Post": {
            "read": [
                "and",
                [">", "due", {"moment": "2026-12-27T12:00:00.000500"}],
                ["==", "day", {"moment": "2026-12-27"}],
                ["<", "price", {"decimal": "19.90"}],
            ]
        }
    }


def test_fields_are_renamed_the_way_the_api_renames_them():
    made = with_rule("r.obj.author_id == r.sub.id || r.obj.team.owner_id == r.sub.id")
    assert get_conditions_for_user(made, ALICE, [Post], ["read"], rename=to_camel) == {
        "Post": {"read": ["or", ["==", "authorId", 1], ["==", "team.ownerId", 1]]}
    }


def test_a_number_that_javascript_would_round_is_refused():
    with pytest.raises(UnsupportedPolicyError, match="in a browser"):
        get_conditions_for_user(with_rule(f"r.obj.id == {2**60}"), ALICE, [Post], ["read"])


def test_the_request_is_checked():
    for request in [(Post, ["read"]), ([Post], "read"), (["read"], [Post])]:
        with pytest.raises(TypeError, match="a list of mapped classes and a list of actions"):
            get_conditions_for_user(with_rule("True"), ALICE, *request)


def describe_team(team: Team | None) -> Any:
    return team and {
        "owner_id": team.owner_id,
        "tier": team.tier,
        "member_ids": sorted(team.member_ids),
    }


def describe_post(post: Post | None, parents: int = 2) -> Any:
    if post is None:
        return None
    columns = ["id", "path", "type", "tenant", "tenant_no", "author_id", "status", "locked"]
    return {
        **{name: getattr(post, name) for name in [*columns, "score", "ratio"]},
        "due": post.due and post.due.isoformat(),
        "day": post.day.isoformat(),
        "price": None if post.price is None else str(post.price),
        "team": describe_team(post.team),
        "open_team": describe_team(post.open_team),
        "shared_ids": sorted(post.shared_ids),
        **({"parent": describe_post(post.parent, parents - 1)} if parents else {}),
    }


def make_shared_cases(session) -> dict[str, Any]:
    posts = session.scalars(select(Post).order_by(Post.id)).all()
    cases = []
    for name, make in MODELS.items():
        rng = random.Random(f"shared {name}")
        for _ in range(20):
            made, (*subject, target, action) = make(rng)
            readable = select(Post.id).where(get_filter_for_user(made, *subject, target, action))
            conditions = get_conditions_for_user(made, *subject, [target], [action])
            cases.append({"conditions": conditions, "allowed": sorted(session.scalars(readable))})
    return {"posts": [describe_post(post) for post in posts], "cases": cases}


def test_the_browser_is_tested_with_the_answers_of_the_database(session):
    cases = json.dumps(make_shared_cases(session), separators=(",", ":")) + "\n"
    if "CASBIN_QUERY_WRITE_CASES" in os.environ:
        SHARED_CASES.write_text(cases)
    assert SHARED_CASES.read_text() == cases, "run: mise run cases"
