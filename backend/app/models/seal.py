from datetime import date, datetime

from sqlalchemy import Date, DateTime, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AuditSeal(Base):
    """A day on which the ends of all logs were written to a place where nobody can change them
    (app.core.seals). The file is the proof, not this row."""

    __tablename__ = "audit_seals"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    key: Mapped[str] = mapped_column(String(200))  # its name in the bucket
    sha256: Mapped[str] = mapped_column(String(64))
    logs: Mapped[int] = mapped_column(Integer)
    sealed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
