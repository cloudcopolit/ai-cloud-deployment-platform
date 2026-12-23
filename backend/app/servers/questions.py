"""Questions to a customer's server: what did an application say, how is it doing. They read and
change nothing, so they need no approval and no signature of the runner; the agent answers only
about applications that CloudPilot runs there.

An answer passes through the database because the server and the browser may talk to different
processes. The table is unlogged: it is in no backup, and a row lives for minutes (ADR-063)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.errors import NotFound
from app.models import Server, ServerQuestion

ALIVE_FOR = timedelta(minutes=2)  # nobody waits longer
KEPT_FOR = timedelta(minutes=5)
INTEREST = timedelta(minutes=2)  # somebody looks at this server: it asks more often
MOST_AT_ONCE = 5


def _now() -> datetime:
    return datetime.now(UTC)


def ask(
    db: Session,
    server: Server,
    environment_id: uuid.UUID,
    asked_by: uuid.UUID,
    kind: str,
    question: dict[str, Any],
) -> ServerQuestion:
    db.execute(delete(ServerQuestion).where(ServerQuestion.created_at < _now() - KEPT_FOR))
    row = ServerQuestion(
        server_id=server.id,
        environment_id=environment_id,
        asked_by=asked_by,
        kind=kind,
        question=question,
    )
    db.add(row)
    db.commit()
    return row


def take(db: Session, server: Server) -> list[ServerQuestion]:
    """What this server has to answer now. Each question is given out once."""
    rows = db.scalars(
        select(ServerQuestion)
        .where(
            ServerQuestion.server_id == server.id,
            ServerQuestion.status == "ASKED",
            ServerQuestion.created_at > _now() - ALIVE_FOR,
        )
        .order_by(ServerQuestion.created_at)
        .limit(MOST_AT_ONCE)
        .with_for_update(skip_locked=True)
    ).all()
    for row in rows:
        row.status = "TAKEN"
    db.commit()
    return list(rows)


def is_watched(db: Session, server: Server) -> bool:
    return (
        db.scalar(
            select(ServerQuestion.id)
            .where(
                ServerQuestion.server_id == server.id,
                ServerQuestion.created_at > _now() - INTEREST,
            )
            .limit(1)
        )
        is not None
    )


def answer(
    db: Session, server: Server, question_id: uuid.UUID, found: dict[str, Any] | None, error: str
) -> None:
    done = db.scalar(
        update(ServerQuestion)
        .where(
            ServerQuestion.id == question_id,
            ServerQuestion.server_id == server.id,
            ServerQuestion.status == "TAKEN",
        )
        .values(status="DONE" if found is not None else "FAILED", answer=found, message=error)
        .returning(ServerQuestion.id)
    )
    db.commit()
    if done is None:
        raise NotFound("Nobody waits for this answer any more.")


def collect(db: Session, question_id: uuid.UUID, asked_by: uuid.UUID) -> ServerQuestion:
    """The answer, once, and only for whoever asked."""
    row = db.get(ServerQuestion, question_id)
    if row is None or row.asked_by != asked_by:
        raise NotFound("This answer is gone. Ask again.")
    if row.status in {"DONE", "FAILED"}:
        db.delete(row)
        db.commit()
    elif row.created_at < _now() - ALIVE_FOR:
        row.status, row.message = "FAILED", "The server did not answer. Is it online?"
    return row
