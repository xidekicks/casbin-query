from __future__ import annotations

import datetime
from decimal import Decimal

import casbin
import pytest
from casbin import util
from casbin_query import UnsupportedPolicyError, batch_enforce
from casbin_query.sqlalchemy import get_filter_for_user
from sqlalchemy import String, TypeDecorator, cast, select, type_coerce
from sqlalchemy.orm import aliased

from .conftest import NOON
from .models import Kind, Post, Team
from .support import ALLOW, DENY, User, enforcer, with_rule

ALICE = User()


def ids(session, made, *request, statement=None):
    statement = select(Post.id) if statement is None else statement
    return set(session.scalars(statement.where(get_filter_for_user(made, *request))))


def every(session):
    return set(session.scalars(select(Post.id)))


def test_a_string_never_equals_a_number(session):
    made = enforcer("r.obj.id == p.obj", [("5",)], policy="obj")
    assert not made.enforce(ALICE, session.get(Post, 5), "read")
    assert ids(session, made, ALICE, Post, "read") == set()


def test_a_number_is_not_rounded_to_fit_the_column(session):
    assert ids(session, with_rule("r.obj.id == 1.5"), ALICE, Post, "read") == set()
    assert ids(session, with_rule("r.obj.id <= 1.5"), ALICE, Post, "read") == {1}
    assert 1 not in ids(session, with_rule("r.obj.id > 1.5"), ALICE, Post, "read")
    assert ids(session, with_rule("r.obj.id == 2.0"), ALICE, Post, "read") == {2}


def test_a_decimal_is_not_rounded_to_fit_the_column(session):
    priced = set(session.scalars(select(Post.id).where(Post.price == Decimal("19.90"))))
    assert priced
    assert ids(session, with_rule("r.obj.price == 19.9"), ALICE, Post, "read") == set()
    exact = User(price=Decimal("19.9"))
    assert ids(session, with_rule("r.obj.price == r.sub.price"), exact, Post, "read") == priced


def test_a_time_with_a_zone_is_not_compared_with_one_without(session):
    user = User(now=NOON.replace(tzinfo=datetime.UTC))
    assert ids(session, with_rule("r.obj.due == r.sub.now"), user, Post, "read") == set()
    with pytest.raises(UnsupportedPolicyError, match="cannot be ordered"):
        ids(session, with_rule("r.obj.due > r.sub.now"), user, Post, "read")


def test_ids_can_be_compared_as_strings(session):
    made = enforcer("r.sub == p.sub && r.obj == p.obj", [("alice", "5", "read")])
    assert made.enforce("alice", "5", "read")
    found = ids(session, made, "alice", cast(Post.id, String), "read")
    assert found == {5}


def test_a_substring_test_is_not_a_list(session):
    with pytest.raises(UnsupportedPolicyError, match="not a list"):
        ids(session, with_rule("r.obj.status in 'draft,published'"), ALICE, Post, "read")
    with pytest.raises(UnsupportedPolicyError, match="one value"):
        ids(session, with_rule("'raf' in r.obj.status"), ALICE, Post, "read")


def test_text_is_not_ordered_because_it_depends_on_the_collation(session):
    with pytest.raises(UnsupportedPolicyError, match="ordered"):
        ids(session, with_rule("r.obj.status > 'a'"), ALICE, Post, "read")


@pytest.mark.parametrize(
    "rule",
    [
        "regexMatch(r.obj.path, '^/a')",
        "keyMatch2(r.obj.path, '/a/:id')",
        "r.obj.author_id == r.obj.team_id",
        "r.obj.missing == 1",
        "r.obj.team == 1",
        "r.obj.shares == 1",
        "r.obj.team_tier == 'pro'",
        "r.obj.shared_ids == 1",
        "r.obj.score",
        "r.obj.score + 1 > 2",
        "r.obj.path.lower() == 'x'",
        "r.obj.__class__ == 1",
        "r.sub.name",
        "nobody(r.obj.path)",
        "unknown == 1",
        "r.obj.score > None",
        "r.obj ==",
    ],
)
def test_what_has_no_translation_raises(session, rule):
    with pytest.raises(UnsupportedPolicyError):
        ids(session, with_rule(rule), ALICE, Post, "read")


def test_a_replaced_function_is_not_translated(session):
    made = with_rule("keyMatch(r.obj.path, '/a/*')")
    made.add_function("keyMatch", lambda *_: False)
    with pytest.raises(UnsupportedPolicyError, match="no translation"):
        ids(session, made, ALICE, Post, "read")


def test_role_patterns_are_not_translated(session):
    made = enforcer(
        "g2(r.obj, p.obj)",
        [("alice", "docs", "read")],
        roles={"g": "_, _", "g2": "_, _"},
        groups=[("g2", "/a/*", "docs")],
    )
    made.add_named_matching_func("g2", util.key_match_func)
    made.build_role_links()
    with pytest.raises(UnsupportedPolicyError, match="matching function"):
        ids(session, made, "alice", Post.path, "read")


def test_unknown_never_grants_and_never_lifts_a_deny(session):
    without_team = set(session.scalars(select(Post.id).where(Post.team_id.is_(None))))
    assert without_team
    for rule in ("r.obj.team.owner_id == 1", "r.obj.team.owner_id != 1"):
        for effect in (ALLOW, DENY):
            columns = "rule, act, eft"
            kind = "allow" if effect == ALLOW else "deny"
            made = enforcer("eval(p.rule)", [(rule, "read", kind)], policy=columns, effect=effect)
            assert not ids(session, made, ALICE, Post, "read") & without_team


def test_role_lookup_accepts_names_of_different_types(session):
    made = enforcer(
        "g(r.sub.id, r.obj.type)",
        policy="act",
        roles={"g": "_, _"},
        groups=[("g", "1", "post"), ("g", "2", "note")],
    )
    assert ids(session, made, ALICE, Post, "read") == set()


def test_an_empty_policy_grants_nothing(session):
    made = enforcer("r.act == p.act && eval(p.rule)", policy="rule, act")
    assert ids(session, made, ALICE, Post, "read") == set()
    assert batch_enforce(made, ALICE, [object()], "read") == [False]


def test_a_disabled_enforcer_allows_everything(session):
    made = with_rule("False")
    made.enable_enforce(False)
    assert made.enforce(ALICE, None, "read")
    assert ids(session, made, ALICE, Post, "read") == every(session)


def test_synced_enforcer(session):
    made = enforcer("r.sub == r.obj.path", kind=casbin.SyncedEnforcer)
    assert ids(session, made, "doc1", Post, "read") == set(
        session.scalars(select(Post.id).where(Post.path == "doc1"))
    )


def test_joining_the_same_table_does_not_change_the_answer(session):
    made = with_rule("r.obj.team.owner_id == 1 || r.obj.parent.author_id == 1")
    alone = ids(session, made, ALICE, Post, "read")
    joined = select(Post.id).outerjoin(Post.team)
    assert alone and ids(session, made, ALICE, Post, "read", statement=joined) == alone


def test_alias(session):
    made = with_rule(
        "r.obj.author_id == 1 || 1 in r.obj.shared_ids || r.obj.parent.team.owner_id == 1"
        " || 1 in r.obj.team.member_ids"
    )
    other = aliased(Post)
    found = ids(session, made, ALICE, other, "read", statement=select(other.id))
    assert found and found == ids(session, made, ALICE, Post, "read")


def test_a_relationship_with_an_extra_condition_leaves_out_closed_teams(session):
    owned = set(session.scalars(select(Post.id).join(Post.team).where(Team.owner_id == 1)))
    open_and_owned = ids(session, with_rule("r.obj.open_team.owner_id == 1"), ALICE, Post, "read")
    assert open_and_owned < owned


def test_an_enum_equals_its_member_and_not_its_value(session):
    notes = set(session.scalars(select(Post.id).where(Post.kind == Kind.note)))
    user = User(kind=Kind.note)
    assert ids(session, with_rule("r.obj.kind == r.sub.kind"), user, Post, "read") == notes
    assert ids(session, with_rule("r.obj.kind == 'note'"), user, Post, "read") == set()


def test_a_uuid_does_not_equal_its_text(session):
    post = session.get(Post, 3)
    assert ids(session, with_rule("r.obj.token == r.sub.t"), User(t=post.token), Post, "read") == {
        3
    }
    text = User(t=str(post.token))
    assert ids(session, with_rule("r.obj.token == r.sub.t"), text, Post, "read") == set()


def test_a_type_that_converts_values_is_not_compared(session):
    class LowerCase(TypeDecorator):
        impl = String
        cache_ok = True

        def process_bind_param(self, value, dialect):
            return value and value.lower()

    made = enforcer("r.obj == p.obj", [("DOC1",)], policy="obj")
    with pytest.raises(UnsupportedPolicyError, match="converts its values"):
        ids(session, made, "alice", type_coerce(Post.path, LowerCase), "read")


def test_values_of_the_user_can_be_any_collection(session):
    expected = set(session.scalars(select(Post.id).where(Post.team_id.in_([1, 2]))))
    for teams in ([1, 2], (1, 2), {1, 2}, {1: "a", 2: "b"}):
        found = ids(
            session, with_rule("r.obj.team_id in r.sub.teams"), User(teams=teams), Post, "read"
        )
        assert found == expected


def test_the_request_is_checked(session):
    made = with_rule("True")
    with pytest.raises(TypeError, match=r"expects \(sub, obj, act\)"):
        get_filter_for_user(made, ALICE, Post)
    with pytest.raises(TypeError, match="exactly one mapped class"):
        get_filter_for_user(made, ALICE, session.get(Post, 1), "read")
    with pytest.raises(TypeError, match="exactly one list"):
        batch_enforce(made, ALICE, Post, "read")


def test_batch_enforce_falls_back_to_enforce():
    made = enforcer("r.sub == p.sub && regexMatch(r.obj, p.obj)", [("alice", "^/a/", "read")])
    assert batch_enforce(made, "alice", ["/a/1", "/b/1"], "read") == [True, False]


def test_batch_enforce_takes_plain_objects():
    made = with_rule("r.obj.owner == r.sub.name && r.obj.due > r.sub.today")
    user = User(today=datetime.date(2026, 1, 1))
    tasks = [
        {"owner": "alice", "due": datetime.date(2026, 2, 1)},
        {"owner": "alice", "due": None},
        {"owner": "bob", "due": datetime.date(2026, 2, 1)},
    ]
    assert batch_enforce(made, user, tasks, "read") == [True, False, False]
