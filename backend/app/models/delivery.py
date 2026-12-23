import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    column,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.type import UUIDPrimaryKeyMixin

# CHECKING, ANALYZING and DEPLOYING are the worker's (GitHub, no AWS); READY and UNDOING wait for
# the deploy runner (AWS, no internet).
OPEN_DELIVERIES = ("CHECKING", "ANALYZING", "READY", "DEPLOYING", "UNDOING")
DELIVERY_STATUSES = (*OPEN_DELIVERIES, "SUCCESS", "FAILED", "BLOCKED", "SUPERSEDED")
_STATUSES_SQL = ",".join(f"'{s}'" for s in DELIVERY_STATUSES)


class Delivery(UUIDPrimaryKeyMixin, Base):
    """The way of one commit into one environment: the repository's own checks, the analysis of
    the new code, and the deployment it became."""

    __tablename__ = "deliveries"
    __table_args__ = (
        CheckConstraint(f"status IN ({_STATUSES_SQL})", name="ck_deliveries_status"),
        Index("ix_deliveries_environment_id_created_at", "environment_id", "created_at"),
        Index(
            "ix_deliveries_next_at",
            "next_at",
            postgresql_where=column("status").in_(OPEN_DELIVERIES),
        ),
    )

    environment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("environments.id", ondelete="RESTRICT")
    )
    repository_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("repositories.id", ondelete="RESTRICT"), index=True
    )
    commit_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("commits.id", ondelete="RESTRICT"), index=True
    )
    branch_name: Mapped[str] = mapped_column(String(255))
    requested_by: Mapped[uuid.UUID | None] = mapped_column(  # None: a push
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    # a pipeline that an admin trusts asked for it: it ran the checks itself, and is one of them
    from_pipeline: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    status: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(Text)
    # the repository's checks as last seen: [{"name", "state"}]
    checks: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("repository_analyses.id", ondelete="RESTRICT"), index=True
    )
    deployment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("deployments.id", ondelete="RESTRICT"), index=True
    )
    # the same delivery on GitHub's page of the repository, when CloudPilot may write there
    github_deployment_id: Mapped[str | None] = mapped_column(String(32))
    github_state: Mapped[str | None] = mapped_column(String(16))
    # when to look again; also the lease of the process that works on it
    next_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
