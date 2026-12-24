import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.type import UUIDPrimaryKeyMixin


class NetworkGuest(UUIDPrimaryKeyMixin, Base):
    """A service of one environment behind a door of another one's network (ADR-092). A door is
    taken from the first plan on, so that no two environments plan with the same one."""

    __tablename__ = "network_guests"
    __table_args__ = (
        Index(
            "uq_network_guests_one_door",
            "host_id",
            "door",
            unique=True,
            postgresql_where=text("left_at IS NULL"),
        ),
        Index(
            "uq_network_guests_one_service",
            "environment_id",
            "service",
            unique=True,
            postgresql_where=text("left_at IS NULL"),
        ),
    )

    environment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("environments.id", ondelete="RESTRICT")
    )
    host_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("environments.id", ondelete="RESTRICT"))
    door: Mapped[int] = mapped_column(Integer)
    service: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
