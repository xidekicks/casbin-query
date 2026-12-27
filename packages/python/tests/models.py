from __future__ import annotations

import datetime
import enum
import uuid
from decimal import Decimal

from sqlalchemy import Column, Enum, ForeignKey, Numeric, Table, and_
from sqlalchemy.ext.associationproxy import association_proxy
from sqlalchemy.orm import DeclarativeBase, Mapped, foreign, mapped_column, relationship, remote


class Base(DeclarativeBase):
    pass


class Kind(enum.Enum):
    note = "note"
    page = "page"


team_member = Table(
    "team_member",
    Base.metadata,
    Column("team_id", ForeignKey("team.id"), primary_key=True),
    Column("user_id", ForeignKey("account.id"), primary_key=True),
)


class Account(Base):
    __tablename__ = "account"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]


class Team(Base):
    __tablename__ = "team"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int]
    tier: Mapped[str | None]
    closed: Mapped[bool] = mapped_column(default=False)
    members: Mapped[list[Account]] = relationship(secondary=team_member)
    member_ids = association_proxy("members", "id")


class Share(Base):
    __tablename__ = "share"
    id: Mapped[int] = mapped_column(primary_key=True)
    post_id: Mapped[int | None] = mapped_column(ForeignKey("post.id"))
    user_id: Mapped[int]


class Post(Base):
    __tablename__ = "post"
    id: Mapped[int] = mapped_column(primary_key=True)
    path: Mapped[str]
    type: Mapped[str]
    tenant: Mapped[str]
    tenant_no: Mapped[int]
    author_id: Mapped[int | None]
    status: Mapped[str | None]
    locked: Mapped[bool | None]
    score: Mapped[int | None]
    ratio: Mapped[float] = mapped_column(default=0.5)
    due: Mapped[datetime.datetime | None]
    day: Mapped[datetime.date]
    price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    kind: Mapped[Kind] = mapped_column(Enum(Kind), default=Kind.note)
    token: Mapped[uuid.UUID] = mapped_column(default=uuid.uuid4)
    team_id: Mapped[int | None] = mapped_column(ForeignKey("team.id"))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("post.id"))

    team: Mapped[Team | None] = relationship()
    parent: Mapped[Post | None] = relationship(remote_side="Post.id")
    shares: Mapped[list[Share]] = relationship()
    shared_ids = association_proxy("shares", "user_id")
    team_tier = association_proxy("team", "tier")
    open_team: Mapped[Team | None] = relationship(
        primaryjoin=lambda: and_(foreign(Post.team_id) == remote(Team.id), ~Team.closed),
        viewonly=True,
    )
