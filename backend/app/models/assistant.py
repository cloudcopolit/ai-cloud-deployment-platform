import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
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


class AssistantQuestion(UUIDPrimaryKeyMixin, Base):
    """A question to the assistant and its answer. Only the person who asked sees it; it is
    deleted after 30 days, or when they say so (ADR-067)."""

    __tablename__ = "assistant_questions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('QUEUED','THINKING','LOOKING','DONE','FAILED')",
            name="ck_assistant_questions_status",
        ),
        Index("ix_assistant_questions_user_id_created_at", "user_id", "created_at"),
        Index("ix_assistant_questions_team_id_created_at", "team_id", "created_at"),
        Index(
            "ix_assistant_questions_open",
            "created_at",
            postgresql_where=text("status IN ('QUEUED','THINKING')"),
        ),
    )

    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teams.id", ondelete="RESTRICT"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    thread_id: Mapped[uuid.UUID] = mapped_column(index=True)  # questions that follow each other
    environment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("environments.id", ondelete="RESTRICT"), index=True
    )
    deployment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("deployments.id", ondelete="RESTRICT"), index=True
    )
    question: Mapped[str] = mapped_column(String(2000))
    about: Mapped[str] = mapped_column(String(200))
    # what the person may do, as it was when they asked; the looks and the plan check again
    may_look_at: Mapped[list[str]] = mapped_column(JSONB)
    may_propose: Mapped[bool] = mapped_column(Boolean)
    status: Mapped[str] = mapped_column(String(10), default="QUEUED", server_default="QUEUED")
    round: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    wanted: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    # what was looked at, in words; never what was found
    steps: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    answer: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error_message: Mapped[str | None] = mapped_column(String(300))
    # a worker that thinks, or a request that looks, has it until then
    held_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # the plan that was made from its suggestion
    used_deployment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("deployments.id", ondelete="RESTRICT"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AssistantNote(UUIDPrimaryKeyMixin, Base):
    """What a look found, for as long as the answer takes. Unlogged like a server's answers: log
    lines of a customer belong in no backup of ours."""

    __tablename__ = "assistant_notes"
    __table_args__ = (
        Index("ix_assistant_notes_question_id_number", "question_id", "number", unique=True),
        {"prefixes": ["UNLOGGED"]},
    )

    question_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("assistant_questions.id", ondelete="RESTRICT")
    )
    number: Mapped[int] = mapped_column(Integer)
    look: Mapped[dict[str, Any]] = mapped_column(JSONB)
    found: Mapped[str | None] = mapped_column(Text)  # None: a server has not answered yet
    failed: Mapped[bool] = mapped_column(Boolean, default=False)
    deployments: Mapped[list[str]] = mapped_column(JSONB, default=list)
    pages: Mapped[list[str]] = mapped_column(JSONB, default=list)
    reading_id: Mapped[uuid.UUID | None] = mapped_column()  # the question to the server
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
