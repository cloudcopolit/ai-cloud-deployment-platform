"""Opens each watched application from outside, once a minute, like a visitor would."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.alerts import state
from app.deploy import verify
from app.models import Environment, EnvironmentServer, Server, SiteCheck
from app.modules.environments.lookup import live_deployment
from app.servers.names import PublicOnly

EVERY = timedelta(minutes=1)
AT_ONCE = 20
DOWN_AFTER, UP_AFTER = 3, 2  # in a row
SILENT_AFTER = timedelta(minutes=5)


@dataclass(frozen=True)
class Due:
    environment_id: uuid.UUID
    url: str | None
    known: bool = True  # False: the address is a guess, and 404 there says nothing


def follow(db: Session, environment: Environment, on: bool) -> None:
    """Start or stop. The caller commits."""
    if on:
        new = insert(SiteCheck).values(environment_id=environment.id)
        db.execute(new.on_conflict_do_nothing())
        return
    if row := db.get(SiteCheck, environment.id):
        db.delete(row)
    state.close_all(db, environment.id, ("SITE_DOWN",))


def _due(db: Session) -> list[Due]:
    """Take what has to be looked at now. Others leave it alone for the next minute."""
    now = datetime.now(UTC)
    rows = db.scalars(
        select(SiteCheck)
        .where(SiteCheck.next_at <= now)
        .order_by(SiteCheck.next_at)
        .limit(AT_ONCE)
        .with_for_update(skip_locked=True)
    ).all()
    found = []
    for row in rows:
        row.next_at = now + EVERY
        if db.get_one(Environment, row.environment_id).power != "ON":
            row.streak = 0  # it sleeps; whatever was counted before says nothing about tomorrow
            continue
        live = live_deployment(db, row.environment_id)
        outputs = (live.outputs if live else None) or {}
        known = outputs.get("health_known") is not False
        found.append(Due(row.environment_id, outputs.get("health_url") or None, known))
    db.commit()
    return found


def _look(url: str, known: bool = True) -> verify.HealthResult:
    return verify.http_health(url, known=known, timeout_s=0, transport=PublicOnly())


def check(db: Session, look: Callable[[str, bool], verify.HealthResult] = _look) -> int:
    """How many were looked at."""
    due = _due(db)
    reachable = [d for d in due if d.url]
    if reachable:
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(
                pool.map(look, [str(d.url) for d in reachable], [d.known for d in reachable])
            )
    else:
        results = []
    for one, result in zip(reachable, results, strict=True):
        _judge(db, one.environment_id, result)
    for one in due:
        if one.url is None:  # nothing runs there any more
            state.close_all(db, one.environment_id)
            db.commit()
    return len(due)


def _judge(db: Session, environment_id: uuid.UUID, result: verify.HealthResult) -> None:
    row = db.get(SiteCheck, environment_id, with_for_update=True)
    if row is None:  # turned off while we looked
        db.rollback()
        return
    said = f"HTTP {result.status_code}" if result.status_code else (result.error or "no answer")
    row.checked_at = datetime.now(UTC)
    row.result = said if not result.latency_ms else f"{said} in {result.latency_ms} ms"
    row.streak = max(row.streak, 0) + 1 if result.passed else min(row.streak, 0) - 1
    environment = db.get_one(Environment, environment_id)
    if row.streak <= -DOWN_AFTER:
        detail = f"The last answer was: {said}."
        state.note(db, environment, "SITE_DOWN", "site", wrong=True, detail=detail)
    elif row.streak >= UP_AFTER:
        state.note(db, environment, "SITE_DOWN", "site", wrong=False)
    db.commit()


def silent_servers(db: Session) -> None:
    """A server that says nothing cannot say that something is wrong."""
    helps = select(EnvironmentServer.server_id).where(
        EnvironmentServer.environment_id == Environment.id
    )
    rows = db.execute(
        select(Environment, Server)
        .join(Server, or_(Server.id == Environment.server_id, Server.id.in_(helps)))
        .where(
            Environment.archived_at.is_(None),
            Environment.settings["alerts"]["resources"].as_boolean(),
            Server.status == "ACTIVE",
        )
    ).all()
    late = datetime.now(UTC) - SILENT_AFTER
    for environment, server in rows:
        if live_deployment(db, environment.id) is None:
            continue
        silent = server.last_seen_at is None or server.last_seen_at < late
        subject = "server" if server.id == environment.server_id else f"server {server.name}"
        state.note(db, environment, "SERVER_SILENT", subject, wrong=silent, detail=server.name)
        db.commit()
