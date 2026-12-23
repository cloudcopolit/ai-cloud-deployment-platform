"""Who did something, as pages show it. The log and the tables keep ids; a name can change, or has
to be forgotten when an account is closed."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User


class Actor(BaseModel):
    """``person``: somebody did it. ``token``: a key of theirs did. ``rule``: CloudPilot did, as
    that person had allowed in advance. ``cloudpilot``: its own part of the work."""

    kind: Literal["person", "token", "rule", "cloudpilot"]
    # empty for a person whose account is closed
    name: str | None = None
    token: str | None = None
    you: bool = False


CLOUDPILOT = Actor(kind="cloudpilot")


class Actors:
    """Names for one answer, read once."""

    def __init__(self, db: Session, ids: Iterable[UUID | None], reader: User) -> None:
        wanted = {id_ for id_ in ids if id_ is not None}
        people = db.scalars(select(User).where(User.id.in_(wanted)))
        self._names = {p.id: p.name or p.github_login or p.email for p in people}
        self._reader = reader.id

    def of(self, id_: UUID | None, token: str | None = None, *, by_rule: bool = False) -> Actor:
        if id_ is None:
            return CLOUDPILOT
        kind: Literal["person", "token", "rule"] = "person"
        if by_rule:
            kind = "rule"
        elif token:
            kind = "token"
        return Actor(kind=kind, name=self._names.get(id_), token=token, you=id_ == self._reader)
