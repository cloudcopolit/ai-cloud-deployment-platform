"""CloudPilot's own people and what they do (ADR-057). Nothing here has anything to do with
``users``: being a customer never makes somebody staff."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.type import UUIDPrimaryKeyMixin


class StaffUser(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "staff_users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('SUPPORT','BILLING','ENGINEER','SUPERADMIN')", name="ck_staff_users_role"
        ),
        CheckConstraint("github_login = lower(github_login)", name="ck_staff_users_login"),
    )

    github_login: Mapped[str] = mapped_column(String(39), unique=True)
    # known from the first sign-in on; a login name can move to somebody else, this cannot
    github_user_id: Mapped[str | None] = mapped_column(String(50), unique=True)
    name: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16))
    added_by: Mapped[uuid.UUID | None] = mapped_column(  # None: on the server's command line
        ForeignKey("staff_users.id", ondelete="RESTRICT")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    signed_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StaffSession(UUIDPrimaryKeyMixin, Base):
    """Kept here rather than in the cookie, so that removing somebody ends it at once."""

    __tablename__ = "staff_sessions"

    staff_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("staff_users.id", ondelete="RESTRICT"), index=True
    )
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ip: Mapped[str | None] = mapped_column(String(64))


class StaffAuditLog(UUIDPrimaryKeyMixin, Base):
    """Everything staff did and every customer they looked at. Append-only (a trigger rejects
    UPDATE and DELETE) and one hash chain."""

    __tablename__ = "staff_audit_logs"
    __table_args__ = (Index("ix_staff_audit_logs_created_at", "created_at"),)

    staff_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("staff_users.id", ondelete="RESTRICT"), index=True
    )
    action: Mapped[str] = mapped_column(String(48))
    target_type: Mapped[str] = mapped_column(String(32))
    target_id: Mapped[str | None] = mapped_column(String(64))
    team_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), index=True
    )
    reason: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    ip: Mapped[str | None] = mapped_column(String(64))
    prev_hash: Mapped[str | None] = mapped_column(String(64))
    entry_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class StaffChange(UUIDPrimaryKeyMixin, Base):
    """Something one person of the staff asked for and a second one has to agree to."""

    __tablename__ = "staff_changes"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('MAKE_SUPERADMIN','PAUSE_PAYING_TEAM','PUBLISH_PRICES','REFUND',"
            "'GIVE_CREDIT','NOTE_BANK_TRANSFER','TAKE_BACK_INVOICE')",
            name="ck_staff_changes_kind",
        ),
        CheckConstraint(
            "status IN ('WAITING','DONE','REFUSED','EXPIRED')", name="ck_staff_changes_status"
        ),
        CheckConstraint(
            "status <> 'DONE' OR (decided_by IS NOT NULL AND decided_by <> asked_by)",
            name="ck_staff_changes_two_people",
        ),
    )

    kind: Mapped[str] = mapped_column(String(32))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="WAITING", index=True)
    asked_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff_users.id", ondelete="RESTRICT"))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("staff_users.id", ondelete="RESTRICT")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Switch(Base):
    """A part of CloudPilot that staff turned off, or off for some teams. ``app.core.switches``
    says which parts there are; one without a row here is on."""

    __tablename__ = "switches"

    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    on: Mapped[bool]
    except_teams: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    note: Mapped[str | None] = mapped_column(String(300))  # what customers read
    changed_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff_users.id", ondelete="RESTRICT"))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LimitOverride(UUIDPrimaryKeyMixin, Base):
    """Another limit than the plan's, for one team and until a day."""

    __tablename__ = "limit_overrides"
    __table_args__ = (
        CheckConstraint("value >= 0", name="ck_limit_overrides_value"),
        Index(
            "uq_limit_overrides_team_id_limit_key",
            "team_id",
            "limit_key",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
    )

    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teams.id", ondelete="RESTRICT"))
    limit_key: Mapped[str] = mapped_column(String(48))
    value: Mapped[int]
    until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str] = mapped_column(Text)
    made_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff_users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
