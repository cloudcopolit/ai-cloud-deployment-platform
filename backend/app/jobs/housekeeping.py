"""What is deleted, and when. The privacy policy promises these times: change both together
(frontend/src/lib/legal/privacy.ts). A worker does it once a day."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import CursorResult, delete, func, text
from sqlalchemy.orm import Session

from app.jobs import farewell
from app.models import (
    AiCall,
    Alert,
    ApiToken,
    AssistantNote,
    AssistantQuestion,
    ConnectedApp,
    Notification,
    RateLimitBucket,
    StaffSession,
    TeamInvitation,
    UserSession,
)

EVERY_S = 24 * 3600.0


def _old() -> dict[str, tuple[Any, Any, timedelta]]:
    """Table, since when, how long."""
    return {
        # the key is the address of a visitor
        "rate_limits": (RateLimitBucket, RateLimitBucket.window_start, timedelta(days=1)),
        # the e-mail address of somebody who may never have answered
        "invitations": (
            TeamInvitation,
            func.coalesce(
                TeamInvitation.accepted_at, TeamInvitation.revoked_at, TeamInvitation.expires_at
            ),
            timedelta(days=30),
        ),
        "api_tokens": (
            ApiToken,
            func.coalesce(ApiToken.revoked_at, ApiToken.expires_at),
            timedelta(days=90),
        ),
        # later than the last key of each
        "connected_apps": (
            ConnectedApp,
            func.coalesce(ConnectedApp.revoked_at, ConnectedApp.expires_at),
            timedelta(days=100),
        ),
        "user_sessions": (UserSession, UserSession.expires_at, timedelta(days=30)),
        "staff_sessions": (StaffSession, StaffSession.expires_at, timedelta(days=90)),
        # a note belongs to a question that nobody waits for any more
        "assistant_notes": (AssistantNote, AssistantNote.created_at, timedelta(minutes=30)),
        "assistant_questions": (
            AssistantQuestion,
            AssistantQuestion.created_at,
            timedelta(days=30),
        ),
        "notifications": (Notification, Notification.created_at, timedelta(days=30)),
        # an open one has no end yet and stays
        "alerts": (Alert, Alert.closed_at, timedelta(days=180)),
        "ai_calls": (AiCall, AiCall.created_at, timedelta(days=400)),
    }


def tidy(db: Session) -> dict[str, int]:
    """How many rows went away, by kind. Several workers may ask; one of them does it."""
    if not db.scalar(text("SELECT pg_try_advisory_xact_lock(hashtext('housekeeping'))")):
        return {}
    now = datetime.now(UTC)
    gone: dict[str, int] = {}
    for name, (model, since, keep) in _old().items():
        old = delete(model).where(since < now - keep)
        result = db.execute(old, execution_options={"synchronize_session": False})
        assert isinstance(result, CursorResult)  # noqa: S101 - what a DELETE returns
        gone[name] = result.rowcount
    db.commit()
    gone["teams"] = farewell.forget(db)
    return gone
