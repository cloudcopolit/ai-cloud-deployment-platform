"""Append-only, hash-chained audit log (ADR-030). Never record secrets here."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from fastapi import Request
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.ratelimit import client_ip
from app.models import AuditLog


@dataclass(frozen=True)
class RequestInfo:
    ip: str | None = None
    user_agent: str | None = None
    correlation_id: str | None = None
    # name of the API token that signed this request in
    token: str | None = None


def request_info(request: Request | None) -> RequestInfo:
    if request is None:
        return RequestInfo()
    return RequestInfo(
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
        correlation_id=getattr(request.state, "correlation_id", None),
        token=getattr(request.state, "api_token", None),
    )


def entry_hash_of(prev_hash: str | None, payload: dict[str, Any]) -> str:
    body = json.dumps({"prev": prev_hash, **payload}, sort_keys=True, default=str)
    return hashlib.sha256(body.encode()).hexdigest()


def _payload(entry: AuditLog) -> dict[str, Any]:
    """What the hash of an entry covers."""
    payload = {
        "team_id": str(entry.team_id),
        "actor_user_id": str(entry.actor_user_id) if entry.actor_user_id else None,
        "action": entry.action,
        "target_type": entry.target_type,
        "target_id": entry.target_id,
        "plan_hash": entry.plan_hash,
        "details": entry.details or {},
    }
    # only where there is one: entries from before tokens were noted keep their hash
    if entry.actor_token:
        payload["actor_token"] = entry.actor_token
    return payload


def record(
    db: Session,
    *,
    team_id: uuid.UUID,
    action: str,
    target_type: str,
    target_id: object | None = None,
    actor_user_id: uuid.UUID | None = None,
    plan_hash: str | None = None,
    request: RequestInfo | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Append one entry. A per-team advisory lock keeps the chain linear under concurrency.
    The caller commits (the entry is part of the caller's transaction)."""
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"audit:{team_id}"})
    prev = db.scalar(
        select(AuditLog.entry_hash)
        .where(AuditLog.team_id == team_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(1)
    )
    info = request or RequestInfo()
    entry = AuditLog(
        team_id=team_id,
        actor_user_id=actor_user_id,
        actor_token=info.token if actor_user_id else None,
        action=action,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        plan_hash=plan_hash,
        ip=info.ip,
        user_agent=(info.user_agent or "")[:255] or None,
        correlation_id=info.correlation_id,
        details=details or {},
        prev_hash=prev,
        # wall-clock, not now(): entries written in one transaction must stay ordered
        created_at=datetime.now(UTC),
    )
    entry.entry_hash = entry_hash_of(prev, _payload(entry))
    db.add(entry)
    db.flush()
    return entry


def check_chain(db: Session, team_id: uuid.UUID) -> tuple[int, uuid.UUID | None]:
    """Recompute every hash of a team. Returns how many entries hold and the first that does
    not: it was altered, or one before it was removed."""
    rows = db.scalars(
        select(AuditLog)
        .where(AuditLog.team_id == team_id)
        .order_by(AuditLog.created_at, AuditLog.id)
        .execution_options(yield_per=1000)
    )
    prev: str | None = None
    count = 0
    try:
        for row in rows:
            if row.prev_hash != prev or row.entry_hash != entry_hash_of(prev, _payload(row)):
                return count, row.id
            prev = row.entry_hash
            count += 1
    finally:
        rows.close()
    return count, None


def verify_chain(db: Session, team_id: uuid.UUID) -> bool:
    return check_chain(db, team_id)[1] is None
