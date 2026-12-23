import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.type import UUIDPrimaryKeyMixin


class Repository(UUIDPrimaryKeyMixin, Base):
    """GitHub repository metadata only. Source code is never stored."""

    __tablename__ = "repositories"
    __table_args__ = (
        UniqueConstraint("project_id", "github_repository_id"),
        CheckConstraint(
            "access_mode IN ('GITHUB_APP','TOKEN','ANONYMOUS')", name="access_mode_valid"
        ),
        CheckConstraint("proven IN ('READ','WRITE')", name="proven_valid"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"), index=True
    )
    github_repository_id: Mapped[str] = mapped_column(String(50))
    owner: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(255))
    url: Mapped[str] = mapped_column(String(500))
    default_branch: Mapped[str] = mapped_column(String(255), default="main")
    # How CloudPilot reached the repository when it was last synced (ADR-021). Never a token.
    is_private: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    access_mode: Mapped[str] = mapped_column(
        String(16), default="ANONYMOUS", server_default=text("'ANONYMOUS'")
    )
    # What the person who connected it may do there, as GitHub said (ADR-082). Empty: nobody showed
    # that they may read it, so CloudPilot reads only what everybody can.
    proven: Mapped[str | None] = mapped_column(String(8))
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    connected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
