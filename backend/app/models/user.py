import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Boolean, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.type import TimestampMixin, UUIDPrimaryKeyMixin


@dataclass(frozen=True)
class TokenAccess:
    """What the token of this request may do at most."""

    id: uuid.UUID
    team_id: uuid.UUID
    permissions: frozenset[str]
    name: str
    environment_id: uuid.UUID | None = None  # the only one it may do anything in
    app: bool = False  # of a connected app: it opens /mcp and nothing else
    # set: no token but CloudPilot's support, who may look until then and change nothing
    visit_until: datetime | None = None


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"
    __allow_unmapped__ = True  # for `token`

    github_user_id: Mapped[str] = mapped_column(String(50), unique=True)
    name: Mapped[str | None] = mapped_column(String(255))
    email: Mapped[str | None] = mapped_column(
        String(320), unique=True
    )  # GitHub emails can be hidden
    avatar_url: Mapped[str | None] = mapped_column(String(500))
    github_login: Mapped[str | None] = mapped_column(String(39), index=True)
    # whether their account at GitHub had a second factor when they last signed in; None: not known
    second_factor: Mapped[bool | None] = mapped_column(Boolean)
    # the person is gone, and with them everything above that led to them
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # set for one request that signed in with an API token; never stored
    token: TokenAccess | None = None

    @property
    def has_second_factor(self) -> bool:
        """They signed in themselves, with a second factor. A key proves neither."""
        return self.token is None and self.second_factor is True
