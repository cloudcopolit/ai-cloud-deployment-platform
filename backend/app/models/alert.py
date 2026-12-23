import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.type import UUIDPrimaryKeyMixin


class Alert(UUIDPrimaryKeyMixin, Base):
    """Something that is wrong with an environment, from when it began until it was over. One row
    for each time; at most one is open for the same thing."""

    __tablename__ = "alerts"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('SITE_DOWN','NOT_RUNNING','CPU_HIGH','MEMORY_HIGH','ERRORS_HIGH',"
            "'STORAGE_LOW','SERVER_SILENT')",
            name="ck_alerts_kind",
        ),
        CheckConstraint("status IN ('OPEN','CLOSED')", name="ck_alerts_status"),
        CheckConstraint(
            "(status = 'CLOSED') = (closed_at IS NOT NULL)", name="ck_alerts_closed_has_time"
        ),
        Index(
            "uq_alerts_one_open",
            "environment_id",
            "kind",
            "subject",
            unique=True,
            postgresql_where=text("status = 'OPEN'"),
        ),
        Index("ix_alerts_environment_opened", "environment_id", "opened_at"),
    )

    environment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("environments.id", ondelete="RESTRICT")
    )
    kind: Mapped[str] = mapped_column(String(20))
    # a service, "database", "cache", "site" or "server"
    subject: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(8), default="OPEN", server_default="OPEN")
    message: Mapped[str] = mapped_column(String(500))
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SiteCheck(Base):
    """An environment that is opened from outside once a minute, and how the last times went."""

    __tablename__ = "site_checks"

    environment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("environments.id", ondelete="RESTRICT"), primary_key=True
    )
    next_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # in a row: below zero they failed, above it they worked
    streak: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    result: Mapped[str | None] = mapped_column(String(200))


class NotificationChannel(UUIDPrimaryKeyMixin, Base):
    """Where a team wants to be told, and about what."""

    __tablename__ = "notification_channels"
    __table_args__ = (
        CheckConstraint("kind IN ('EMAIL','SLACK','WEBHOOK')", name="ck_channels_kind"),
        CheckConstraint("(kind = 'EMAIL') = (user_id IS NOT NULL)", name="ck_channels_email_user"),
        CheckConstraint(
            "kind = 'EMAIL' OR sealed IS NOT NULL OR removed_at IS NOT NULL",
            name="ck_channels_have_address",
        ),
    )

    team_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), index=True
    )
    kind: Mapped[str] = mapped_column(String(10))
    name: Mapped[str] = mapped_column(String(80))
    # e-mail goes to a member of the team and to nobody else
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    # nothing: every project of the team
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"), index=True
    )
    topics: Mapped[list[str]] = mapped_column(JSONB)
    # address and signing key, encrypted (app.alerts.box); never shown again
    sealed: Mapped[str | None] = mapped_column(Text)
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(300))
    created_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Notification(UUIDPrimaryKeyMixin, Base):
    """One message to one channel. It is written with what it tells about, in one transaction, and
    sent by a worker."""

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint("status IN ('QUEUED','SENT','GIVEN_UP')", name="ck_notifications_status"),
        Index(
            "ix_notifications_waiting",
            "next_at",
            postgresql_where=text("status = 'QUEUED'"),
        ),
    )

    channel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("notification_channels.id", ondelete="RESTRICT"), index=True
    )
    environment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("environments.id", ondelete="RESTRICT"), index=True
    )
    event: Mapped[str] = mapped_column(String(32))
    message: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(10), default="QUEUED", server_default="QUEUED")
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    next_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
