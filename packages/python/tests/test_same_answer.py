from __future__ import annotations

import os
import random
from decimal import Decimal

import pytest
from casbin_query import batch_enforce
from casbin_query.sqlalchemy import get_filter_for_user, validate_policy
from sqlalchemy import func, select

from .conftest import NOON, PATHS
from .models import Post
from .support import ALLOW, BOTH, DENY, PRIORITY, User, enforcer

PATH = Post.path
ROUNDS = int(os.environ.get("CASBIN_QUERY_ROUNDS", "40"))
ALICE = User(
    1,
    "alice",
    tenant="t1",
    age=30,
    tags=["draft", "x"],
    limit=4.5,
    now=NOON,
    today=NOON.date(),
    budget=Decimal("19.9"),
)
SUBJECTS = ["alice", "editor", "member", "admin"]
ACTIONS = ["read", "write"]
GROUPS = [("g", "alice", "editor"), ("g", "editor", "member"), ("g", "bob", "admin")]
CONDITIONS = [
    "r.obj.author_id == r.sub.id",
    "r.obj.author_id != 2",
    "r.obj.author_id == None",
    "r.obj.author_id == '1'",
    "r.obj.status == 'published'",
    "r.obj.status in ('draft', 'published')",
    "r.obj.status not in ('draft', None)",
    "r.obj.status in r.sub.tags",
    "r.obj.score > 4",
    "r.obj.score <= 5",
    "5 < r.obj.score",
    "r.obj.score >= r.sub.limit",
    "r.obj.score == 5.5",
    "r.obj.ratio > 1",
    "r.obj.due > r.sub.now",
    "r.obj.due <= r.sub.now",
    "r.obj.due == r.sub.now",
    "r.obj.day <= r.sub.today",
    "r.obj.day == r.sub.now",
    "r.obj.price < 20",
    "r.obj.price == r.sub.budget",
    "r.obj.price == 19.9",
    "r.obj.price > 19.895",
    "r.obj.price <= 19.899",
    "r.obj.locked == True",
    "!r.obj.locked",
    "r.obj.team.owner_id == r.sub.id",
    "r.obj.team.tier != 'free'",
    "r.obj.team.tier == None",
    "r.obj.open_team.owner_id == 1",
    "r.obj.parent.author_id == r.sub.id",
    "r.obj.parent.team.owner_id == 1",
    "r.obj.parent.parent.score > 4",
    "r.sub.id in r.obj.shared_ids",
    "r.sub.id not in r.obj.shared_ids",
    "r.sub.id in r.obj.team.member_ids",
    "r.obj.tenant == r.sub.tenant",
    "r.sub.age > 18",
    "r.sub.age > 40",
    "keyMatch(r.obj.path, '/a/*')",
    "keyMatch(r.obj.path, '*')",
    "keyMatch(r.obj.path, 'doc1')",
]


def condition(rng: random.Random) -> str:
    a, b, c = rng.sample(CONDITIONS, 3)
    return rng.choice(
        [
            a,
            f"{a} && {b}",
            f"({a}) || ({b})",
            f"!({a})",
            f"!({a} && {b})",
            f"({a} || {b}) && !({c})",
            "True",
        ]
    )


def some(rng: random.Random, most: int, make):
    return [make() for _ in range(rng.randint(0, most))]


def acl(rng):
    rules = some(rng, 8, lambda: (rng.choice(SUBJECTS), rng.choice(PATHS), rng.choice(ACTIONS)))
    made = enforcer("r.sub == p.sub && r.obj == p.obj && r.act == p.act", rules)
    return made, ("alice", PATH, "read")


def rbac(rng):
    rules = some(rng, 8, lambda: (rng.choice(SUBJECTS), rng.choice(PATHS), rng.choice(ACTIONS)))
    made = enforcer(
        "g(r.sub, p.sub) && r.obj == p.obj && r.act == p.act",
        rules,
        roles={"g": "_, _"},
        groups=GROUPS,
    )
    return made, ("alice", PATH, "read")


def resource_roles(rng):
    names = ["group1", "group2", "doc3"]
    rules = some(rng, 4, lambda: (rng.choice(SUBJECTS), rng.choice(names), rng.choice(ACTIONS)))
    made = enforcer(
        "g(r.sub, p.sub) && g2(r.obj, p.obj) && r.act == p.act",
        rules,
        roles={"g": "_, _", "g2": "_, _"},
        groups=[
            *GROUPS,
            ("g2", "group1", "group2"),
            *(("g2", path, rng.choice(names[:2])) for path in PATHS[:7]),
        ],
    )
    return made, ("alice", PATH, "read")


def tenant_in_request(rng):
    tenants = ["t1", "t2"]
    rules = some(
        rng,
        6,
        lambda: (
            rng.choice(SUBJECTS),
            rng.choice(tenants),
            rng.choice(["post", "note"]),
            rng.choice(ACTIONS),
        ),
    )
    made = enforcer(
        "g(r.sub, p.sub, r.dom) && r.dom == p.dom && r.obj.tenant == r.dom"
        " && r.obj.type == p.obj && r.act == p.act",
        rules,
        request="sub, dom, obj, act",
        policy="sub, dom, obj, act",
        roles={"g": "_, _, _"},
        groups=[("g", "alice", "editor", "t1"), ("g", "alice", "member", "t2")],
    )
    return made, ("alice", rng.choice(tenants), Post, "read")


def tenant_of_object(rng):
    column = rng.choice(["tenant", "tenant_no"])
    names = ["t1", "t2", "9"] if column == "tenant" else ["1", "2", "x"]
    made = enforcer(
        f"g(r.sub.name, p.sub, r.obj.{column}) && r.act == p.act",
        [("editor", "read"), *some(rng, 2, lambda: (rng.choice(SUBJECTS), rng.choice(ACTIONS)))],
        policy="sub, act",
        roles={"g": "_, _, _"},
        groups=some(
            rng, 5, lambda: ("g", "alice", rng.choice(["editor", "member"]), rng.choice(names))
        ),
    )
    return made, (ALICE, Post, "read")


def role_of_object(rng):
    made = enforcer(
        "g(r.sub.name, r.obj.type) && r.act == p.act",
        [("read",)],
        policy="act",
        roles={"g": "_, _"},
        groups=some(rng, 3, lambda: ("g", "alice", rng.choice(["post", "note", "other"]))),
    )
    return made, (ALICE, Post, "read")


def key_match(rng):
    patterns = ["/a/*", "/a/b/*", "/b/1", "*"]
    rules = some(
        rng, 5, lambda: (rng.choice(SUBJECTS), rng.choice(patterns), rng.choice([*ACTIONS, "*"]))
    )
    made = enforcer(
        "r.sub == p.sub && keyMatch(r.obj, p.obj) && (r.act == p.act || p.act == '*')", rules
    )
    return made, ("alice", PATH, "read")


def abac_in_the_model(rng):
    return enforcer(f"r.sub.id == r.obj.author_id || {condition(rng)}"), (ALICE, Post, "read")


def abac_rules(effect):
    kinds = ["allow", "allow", "deny", "other"]

    def make(rng):
        rules = some(
            rng,
            6,
            lambda: (
                rng.choice(SUBJECTS),
                condition(rng),
                rng.choice([*ACTIONS, "read"]),
                rng.choice(kinds),
            ),
        )
        made = enforcer(
            "g(r.sub.name, p.sub) && r.act == p.act && eval(p.rule)",
            rules,
            policy="sub, rule, act, eft",
            roles={"g": "_, _"},
            effect=effect,
            groups=GROUPS,
        )
        return made, (ALICE, Post, "read")

    return make


MODELS = {
    "acl": acl,
    "rbac": rbac,
    "resource roles": resource_roles,
    "tenant in request": tenant_in_request,
    "tenant of object": tenant_of_object,
    "role of object": role_of_object,
    "keyMatch": key_match,
    "abac in the model": abac_in_the_model,
    "abac allow": abac_rules(ALLOW),
    "abac deny": abac_rules(DENY),
    "abac allow and deny": abac_rules(BOTH),
    "abac priority": abac_rules(PRIORITY),
}


@pytest.mark.parametrize("name", MODELS)
def test_filter_matches_enforce(session, name):
    rng = random.Random(name)
    posts = session.scalars(select(Post).order_by(Post.id)).all()
    compared = selective = 0
    for _ in range(ROUNDS):
        made, request = MODELS[name](rng)
        place = next(i for i, value in enumerate(request) if value is Post or value is PATH)
        objects = [post if request[place] is Post else post.path for post in posts]

        answers = {}
        for post, item in zip(posts, objects):
            try:
                answers[post.id] = made.enforce(*request[:place], item, *request[place + 1 :])
            except Exception:
                continue

        query = select(Post).where(get_filter_for_user(made, *request))
        found = {post.id for post in session.scalars(query)}
        policy = (made.model.to_text(), made.get_policy())
        expected = {number for number, allowed in answers.items() if allowed}
        assert found & answers.keys() == expected, policy

        batch = batch_enforce(made, *request[:place], objects, *request[place + 1 :])
        assert {post.id for post, allowed in zip(posts, batch) if allowed} == found, policy

        assert session.scalar(select(func.count()).select_from(query.subquery())) == len(found)
        page = session.scalars(query.order_by(Post.id).limit(5).offset(5)).all()
        assert [post.id for post in page] == sorted(found)[5:10]

        compared += len(answers)
        selective += 0 < len(expected) < len(posts)
    assert compared > ROUNDS * len(posts) * 0.4
    assert selective > ROUNDS * 0.1


def test_validate_accepts_every_working_policy():
    rng = random.Random(5)
    rules_that_never_match = (
        "r.obj.author_id == '1'",
        "r.obj.score == 5.5",
        "r.obj.price == 19.9",
    )
    for name in MODELS.keys() - {"abac in the model"}:
        for _ in range(20):
            made, request = MODELS[name](rng)
            rules = str(made.get_policy())
            if not any(text in rules for text in rules_that_never_match):
                validate_policy(made, PATH if request[1] is PATH else Post)
