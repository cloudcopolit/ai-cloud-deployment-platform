from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.type import TimestampMixin, UUIDPrimaryKeyMixin


class Team(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "teams"

    name: Mapped[str] = mapped_column(String(255))
    # members may ask the assistant; an admin decided it, because a language model reads along
    assistant: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # members may connect apps of others, whose models read along as well
    apps: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # CloudPilot's staff stopped new work of this team; what runs goes on, and can be removed
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paused_reason: Mapped[str | None] = mapped_column(String(300))  # the team reads it
    # an invoice was not paid in time; new work waits until it is, what runs goes on
    unpaid_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # an owner ended it
    # its reports, designs and settings were deleted, a month after it ended
    forgotten_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
