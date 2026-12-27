from collections.abc import Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated, Any

import casbin
from casbin_query.fastapi import get_filter_for_current_user
from casbin_query.sqlalchemy import get_conditions_for_user, validate_policy
from fastapi import Depends, FastAPI, Header, HTTPException
from sqlalchemy import ColumnElement, create_engine, func, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from sqlalchemy.pool import StaticPool

MODEL = """
[request_definition]
r = sub, obj, act

[policy_definition]
p = role, rule, act, eft

[role_definition]
g = _, _

[policy_effect]
e = some(where (p.eft == allow)) && !some(where (p.eft == deny))

[matchers]
m = g(r.sub.name, p.role) && r.act == p.act && eval(p.rule)
"""


class Base(DeclarativeBase):
    pass


class Post(Base):
    __tablename__ = "post"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str]
    author_id: Mapped[int] = mapped_column(index=True)
    status: Mapped[str]


@dataclass
class User:
    id: int
    name: str


engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})


def make_enforcer() -> casbin.Enforcer:
    model = casbin.Model()
    model.load_model_from_text(MODEL)
    enforcer = casbin.Enforcer(model)
    enforcer.add_policy("member", "r.obj.status == 'published'", "read", "allow")
    enforcer.add_policy("member", "r.obj.author_id == r.sub.id", "read", "allow")
    enforcer.add_policy("member", "r.obj.author_id == r.sub.id", "update", "allow")
    enforcer.add_policy("member", "True", "create", "allow")
    enforcer.add_policy("member", "r.obj.status == 'archived'", "read", "deny")
    enforcer.add_role_for_user("ann", "member")
    enforcer.add_role_for_user("bob", "member")
    return enforcer


enforcer = make_enforcer()


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_policy(enforcer, Post)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all(
            [
                Post(title="Ann's draft", author_id=1, status="draft"),
                Post(title="Ann's news", author_id=1, status="published"),
                Post(title="Bob's draft", author_id=2, status="draft"),
                Post(title="Bob's old news", author_id=2, status="archived"),
            ]
        )
        session.commit()
    yield


app = FastAPI(lifespan=lifespan)


def get_db() -> Iterator[Session]:
    with Session(engine) as session:
        yield session


def get_current_user(x_user: Annotated[int, Header()] = 1) -> User:
    return User(x_user, {1: "ann", 2: "bob"}.get(x_user, "guest"))


Database = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]
Readable = Annotated[
    ColumnElement[bool],
    Depends(get_filter_for_current_user(enforcer, get_current_user, Post, "read")),
]


@app.get("/me/conditions")
def get_my_conditions(user: CurrentUser) -> dict[str, dict[str, Any]]:
    return get_conditions_for_user(enforcer, user, [Post], ["create", "update"])


@app.get("/posts")
def list_posts(db: Database, readable: Readable, page: int = 1) -> dict[str, Any]:
    query = select(Post).where(readable)
    posts = db.scalars(query.order_by(Post.id).limit(20).offset(20 * (page - 1)))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    return {"total": total, "posts": [describe(post) for post in posts]}


@app.get("/posts/{post_id}")
def get_post(post_id: int, db: Database, readable: Readable) -> dict[str, Any]:
    post = db.scalar(select(Post).where(Post.id == post_id, readable))
    if post is None:
        raise HTTPException(404)
    return describe(post)


def describe(post: Post) -> dict[str, Any]:
    return {
        "id": post.id,
        "title": post.title,
        "author_id": post.author_id,
        "status": post.status,
    }
