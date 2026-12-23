"""Support that looks at a customer's pages with the customer's consent (ADR-075), and what
CloudPilot tells everybody about itself."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.type import UUIDPrimaryKeyMixin


class SupportConsent(UUIDPrimaryKeyMixin, Base):
    """An owner lets CloudPilot's staff look at the team's pages, for a while."""

    __tablename__ = "support_consents"
    __table_args__ = (
        Index(
            "uq_support_consents_open",
            "team_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
    )

    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teams.id", ondelete="RESTRICT"))
    given_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    given_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SupportVisit(UUIDPrimaryKeyMixin, Base):
    """Somebody of the staff who looks. First the key opens the door once; then a new one is the
    session, for half an hour."""

    __tablename__ = "support_visits"

    consent_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("support_consents.id", ondelete="RESTRICT"), index=True
    )
    team_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), index=True
    )
    staff_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff_users.id", ondelete="RESTRICT"))
    staff_login: Mapped[str] = mapped_column(String(39))
    reason: Mapped[str] = mapped_column(Text)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    told_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # who allowed it


class Announcement(UUIDPrimaryKeyMixin, Base):
    """Something customers should know about CloudPilot itself: on the status page, and on top of
    every page as long as it goes on."""

    __tablename__ = "announcements"
    __table_args__ = (
        CheckConstraint("kind IN ('INCIDENT','MAINTENANCE')", name="ck_announcements_kind"),
        CheckConstraint("ends_at IS NULL OR ends_at >= starts_at", name="ck_announcements_order"),
        Index("ix_announcements_starts_at", "starts_at"),
    )

    kind: Mapped[str] = mapped_column(String(12))
    title: Mapped[str] = mapped_column(String(120))
    parts: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    # [{"at": …, "text": …}], the first is what was said at the beginning
    said: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # an incident's: over
    made_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff_users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ProcessBeat(Base):
    """When one of our processes was last there. For the status page; alarms look at metrics."""

    __tablename__ = "process_beats"

    service: Mapped[str] = mapped_column(String(16), primary_key=True)
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
