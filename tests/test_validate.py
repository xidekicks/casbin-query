from __future__ import annotations

import pytest

from casbin_query import UnsupportedPolicyError
from casbin_query.sqlalchemy import validate_policy

from .models import Post, Team
from .support import enforcer, with_rule


def policy(*rules):
    return enforcer(
        "r.act == p.act && eval(p.rule)", [(r, "read") for r in rules], policy="rule, act"
    )


def test_every_problem_is_listed():
    made = policy(
        "r.obj.author_id == r.sub.id",
        "r.obj.autor_id == r.sub.id",
        "r.sub.admin && regexMatch(r.obj.path, '^/a')",
        "r.obj.author_id == '1'",
        "r.obj.status > r.sub.level",
        "r.obj ==",
    )
    with pytest.raises(UnsupportedPolicyError) as caught:
        validate_policy(made, Post)
    text = str(caught.value)
    assert "Post has no column 'autor_id'" in text
    assert "no translation: regexMatch(r.obj.path, '^/a')" in text
    assert "types never match: r.obj.author_id == '1'" in text
    assert "ordered differently" in text
    assert "invalid expression" in text
    assert "r.obj.author_id == r.sub.id" not in text


def test_a_rule_may_be_about_any_of_the_models():
    made = policy("r.obj.author_id == r.sub.id", "r.obj.owner_id == r.sub.id")
    validate_policy(made, Post, Team)
    with pytest.raises(UnsupportedPolicyError, match="Team has no column"):
        validate_policy(made, Team)


def test_the_matcher_is_checked_without_policies():
    validate_policy(enforcer("r.sub.id == r.obj.author_id"), Post)
    with pytest.raises(UnsupportedPolicyError, match="no column 'owner'"):
        validate_policy(enforcer("r.sub.id == r.obj.owner"), Post)


def test_arguments():
    with pytest.raises(TypeError, match="pass the mapped classes"):
        validate_policy(with_rule("True"))
    made = enforcer("r.sub == r.res.path", request="sub, res, act")
    with pytest.raises(TypeError, match="object_name"):
        validate_policy(made, Post)
    validate_policy(made, Post, object_name="res")
