from __future__ import annotations

import datetime
import os
import random
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from .models import Account, Base, Kind, Post, Share, Team

PATHS = ["/a/1", "/a/2", "/a/b/1", "/b/1", "/b/2", "/A/1", "/a/", "/a", "doc1", "doc2", "doc3"]
NOON = datetime.datetime(2026, 12, 27, 12, 0, 0, 500)
MICROSECOND = datetime.timedelta(microseconds=1)
POSTGRES = os.environ.get("CASBIN_QUERY_POSTGRES_URL")
URLS = ["sqlite://", *([POSTGRES] if POSTGRES else [])]


@pytest.fixture(scope="session", params=URLS, ids=lambda url: url.split(":")[0])
def engine(request):
    engine = create_engine(request.param)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        fill(session, random.Random(11))
    yield engine
    engine.dispose()


@pytest.fixture
def session(engine):
    with Session(engine) as session:
        yield session


def fill(session: Session, rng: random.Random) -> None:
    accounts = [Account(id=number, name=f"user{number}") for number in range(1, 6)]
    teams = [
        Team(
            id=number,
            owner_id=rng.choice([1, 2, 3]),
            tier=rng.choice(["pro", "free", None]),
            closed=rng.random() < 0.3,
            members=rng.sample(accounts, rng.randint(0, 3)),
        )
        for number in range(1, 7)
    ]
    session.add_all([*accounts, *teams])
    session.flush()
    for number in range(1, 61):
        post = Post(
            id=number,
            path=rng.choice(PATHS),
            type=rng.choice(["post", "note"]),
            tenant=rng.choice(["t1", "t2", "t3"]),
            tenant_no=rng.choice([1, 2, 3]),
            author_id=rng.choice([1, 2, 3, None]),
            status=rng.choice(["draft", "published", None]),
            locked=rng.choice([True, False, None]),
            score=rng.choice([0, 5, 9, None]),
            ratio=rng.choice([0.5, 1.5]),
            due=rng.choice(
                [None, *(NOON + datetime.timedelta(microseconds=n) for n in (-1, 0, 1))]
            ),
            day=NOON.date() + datetime.timedelta(days=rng.randint(-1, 1)),
            price=rng.choice([None, Decimal("19.89"), Decimal("19.90"), Decimal("20")]),
            kind=rng.choice(list(Kind)),
            team_id=rng.choice([*range(1, 7), None]),
            parent_id=rng.choice([None, *range(1, number)]),
        )
        session.add(post)
        session.flush()
        for user_id in rng.sample(range(1, 6), rng.randint(0, 2)):
            session.add(Share(post_id=post.id, user_id=user_id))
    session.commit()
