import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.type import UUIDPrimaryKeyMixin


def of_a_client(table: str) -> ForeignKeyConstraint:
    """``client_id`` names a client of the same team, or nobody. The database sees to it."""
    return ForeignKeyConstraint(
        ["team_id", "client_id"],
        ["clients.team_id", "clients.id"],
        name=f"fk_{table}_client",
        ondelete="RESTRICT",
    )


class Client(UUIDPrimaryKeyMixin, Base):
    """Somebody a team works for (ADR-088). Projects, AWS accounts, servers and people can belong
    to one, and then they do not mix with those of another."""

    __tablename__ = "clients"
    __table_args__ = (
        UniqueConstraint("team_id", "id", name="uq_clients_team_id_id"),
        CheckConstraint("report_language IN ('en','ar')", name="report_language"),
        Index(
            "uq_clients_team_id_name",
            "team_id",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("archived_at IS NULL"),
        ),
    )

    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teams.id", ondelete="RESTRICT"))
    name: Mapped[str] = mapped_column(String(120))
    report_language: Mapped[str] = mapped_column(String(2), default="en", server_default="en")
    created_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
