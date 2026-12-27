import asyncio
import random
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header
from fastapi.testclient import TestClient
from sqlalchemy import ColumnElement, create_engine, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from sqlmodel import Field, SQLModel

from casbin_query.fastapi import get_filter_for_current_user
from casbin_query.sqlalchemy import get_filter_for_user

from .conftest import fill
from .models import Base, Post
from .support import User, with_rule

OWN = with_rule("r.obj.author_id == r.sub.id")


def test_fastapi():
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        fill(session, random.Random(1))

    def get_current_user(x_user: Annotated[int, Header()]) -> User:
        return User(x_user)

    app = FastAPI()
    readable = get_filter_for_current_user(OWN, get_current_user, Post, "read")

    @app.get("/posts")
    def list_posts(where: Annotated[ColumnElement[bool], Depends(readable)]) -> list[Any]:
        with Session(engine) as session:
            return list(session.scalars(select(Post.author_id).where(where)))

    client = TestClient(app)
    for number in (1, 2):
        found = client.get("/posts", headers={"x-user": str(number)}).json()
        assert found and set(found) == {number}
    assert client.get("/openapi.json").status_code == 200


def test_async_session():
    async def run() -> list[int]:
        engine = create_async_engine("sqlite+aiosqlite://")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with AsyncSession(engine) as session:
            await session.run_sync(lambda sync: fill(sync, random.Random(1)))
            where = get_filter_for_user(OWN, User(1), Post, "read")
            found = list(await session.scalars(select(Post.author_id).where(where)))
        await engine.dispose()
        return found

    found = asyncio.run(run())
    assert found and set(found) == {1}


def test_sqlmodel():
    class Hero(SQLModel, table=True):
        id: int = Field(primary_key=True)
        name: str
        author_id: int | None = None

    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    made = with_rule("r.obj.author_id == r.sub.id || r.obj.name == 'shared'")
    with Session(engine) as session:
        session.add_all(
            [
                Hero(id=1, name="mine", author_id=1),
                Hero(id=2, name="shared"),
                Hero(id=3, name="other", author_id=2),
            ]
        )
        session.commit()
        where = get_filter_for_user(made, User(1), Hero, "read")
        assert set(session.scalars(select(Hero.id).where(where))) == {1, 2}


def test_example():
    from examples.fastapi_app import app

    with TestClient(app) as client:
        ann = client.get("/posts", headers={"x-user": "1"}).json()
        assert ann == {
            "total": 2,
            "posts": [
                {"id": 1, "title": "Ann's draft", "can_edit": True},
                {"id": 2, "title": "Ann's news", "can_edit": True},
            ],
        }
        bob = client.get("/posts", headers={"x-user": "2"}).json()
        assert [post["title"] for post in bob["posts"]] == ["Ann's news", "Bob's draft"]
        assert [post["can_edit"] for post in bob["posts"]] == [False, True]
        assert client.get("/posts", headers={"x-user": "3"}).json()["total"] == 0
        assert client.get("/posts/1", headers={"x-user": "2"}).status_code == 404
