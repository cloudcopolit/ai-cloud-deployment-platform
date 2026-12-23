"""CloudPilot's staff look at a customer's pages (ADR-075): only while an owner allows it, for
half an hour at a time, and without any way to change something. It is written in both logs, and the
owner who allowed it gets a mail."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.alerts.send import NotSentError, mail
from app.core import audit
from app.core.config import settings
from app.core.errors import Conflict, NotFound
from app.core.one_time_secrets import SUPPORT_DOOR, SUPPORT_VISIT, digest, digest_of, new_secret
from app.core.permissions import Permission, require
from app.models import SupportConsent, SupportVisit, Team, User
from app.models.user import TokenAccess
from app.modules.support.schemas import SupportRead, VisitRead

logger = logging.getLogger("cloudpilot.worker")
VISIT = timedelta(minutes=30)
# what somebody who may only look sees, and not a value, a log of the application or an invoice
MAY: frozenset[Permission] = frozenset({"view", "team", "details"})


def _now() -> datetime:
    return datetime.now(UTC)


def consent_of(db: Session, team_id: uuid.UUID) -> SupportConsent | None:
    return db.scalar(
        select(SupportConsent).where(
            SupportConsent.team_id == team_id,
            SupportConsent.ended_at.is_(None),
            SupportConsent.until > _now(),
        )
    )


# ───────────────────────── the customer ─────────────────────────
def read(db: Session, team_id: uuid.UUID, user: User) -> SupportRead:
    require(db, user, team_id, "own")
    consent = consent_of(db, team_id)
    giver = db.get(User, consent.given_by) if consent else None
    visits = db.scalars(
        select(SupportVisit)
        .where(SupportVisit.team_id == team_id, SupportVisit.opened_at.is_not(None))
        .order_by(SupportVisit.opened_at.desc())
        .limit(20)
    )
    return SupportRead(
        until=consent.until if consent else None,
        given_by=(giver.name or giver.email) if giver else None,
        visits=[VisitRead.model_validate(visit) for visit in visits],
    )


def allow(
    db: Session, team_id: uuid.UUID, user: User, hours: int, request: Request | None = None
) -> SupportRead:
    require(db, user, team_id, "own")
    _end(db, team_id)
    until = _now() + timedelta(hours=hours)
    db.add(SupportConsent(team_id=team_id, given_by=user.id, until=until))
    db.flush()
    _note(db, team_id, user, request, "SUPPORT_ALLOWED", hours=hours)
    db.commit()
    return read(db, team_id, user)


def stop(
    db: Session, team_id: uuid.UUID, user: User, request: Request | None = None
) -> SupportRead:
    """At once: a visit that is going on ends with it."""
    require(db, user, team_id, "own")
    if _end(db, team_id):
        _note(db, team_id, user, request, "SUPPORT_ENDED")
    db.commit()
    return read(db, team_id, user)


def _end(db: Session, team_id: uuid.UUID) -> bool:
    """The caller commits."""
    row = db.scalar(
        select(SupportConsent)
        .where(SupportConsent.team_id == team_id, SupportConsent.ended_at.is_(None))
        .with_for_update()
    )
    if row is None:
        return False
    was_open = row.until > _now()
    row.ended_at = _now()
    db.flush()
    return was_open


def _note(
    db: Session,
    team_id: uuid.UUID,
    user: User | None,
    request: Request | None,
    action: str,
    **details: object,
) -> None:
    audit.record(
        db,
        team_id=team_id,
        action=action,
        target_type="team",
        target_id=team_id,
        actor_user_id=user.id if user else None,
        request=audit.request_info(request),
        details=details,
    )


# ───────────────────────── the visit ─────────────────────────
def prepare(
    db: Session, team_id: uuid.UUID, staff_id: uuid.UUID, staff_login: str, reason: str
) -> str:
    """The address that opens the door once, within a minute. The caller checked who may, notes
    it, and commits."""
    consent = consent_of(db, team_id)
    if consent is None:
        raise Conflict("No owner of this team allows support to look at the moment. Ask them.")
    key, key_hash = new_secret(SUPPORT_DOOR)
    db.add(
        SupportVisit(
            consent_id=consent.id,
            team_id=team_id,
            staff_id=staff_id,
            staff_login=staff_login,
            reason=reason,
            key_hash=key_hash,
            expires_at=_now() + timedelta(minutes=1),
        )
    )
    db.flush()
    # behind the #, so that it reaches no log of a server
    return f"{settings.frontend_url}/support#{key}"


def _open_visit(db: Session, key_hash: str) -> tuple[SupportVisit, SupportConsent] | None:
    row = db.execute(
        select(SupportVisit, SupportConsent)
        .join(SupportConsent, SupportConsent.id == SupportVisit.consent_id)
        .where(
            SupportVisit.key_hash == key_hash,
            SupportVisit.ended_at.is_(None),
            SupportVisit.expires_at > _now(),
            SupportConsent.ended_at.is_(None),
            SupportConsent.until > _now(),
        )
        .with_for_update(of=SupportVisit)
    ).one_or_none()
    return (row[0], row[1]) if row else None


def enter(db: Session, door_key: str) -> tuple[str, uuid.UUID]:
    """The key of the session, and the team. The door's key is worth nothing afterwards."""
    found = _open_visit(db, digest_of(door_key, SUPPORT_DOOR))
    if found is None or found[0].opened_at is not None:
        raise NotFound("This way in was used already, or the minute for it is over.")
    visit, consent = found
    key, visit.key_hash = new_secret(SUPPORT_VISIT)
    visit.opened_at = _now()
    visit.expires_at = min(_now() + VISIT, consent.until)
    _note(
        db,
        visit.team_id,
        None,
        None,
        "SUPPORT_LOOKED",
        staff=visit.staff_login,
        reason=visit.reason,
    )
    db.commit()
    return key, visit.team_id


def sign_in(db: Session, key: str) -> User | None:
    """The owner who allowed it, with no more than the right to look at this one team."""
    if len(key) > 100:
        return None
    found = _open_visit(db, digest(key))
    if found is None or found[0].opened_at is None:
        db.rollback()
        return None
    visit, consent = found
    user = db.get_one(User, consent.given_by)
    user.token = TokenAccess(
        visit.id,
        visit.team_id,
        MAY,
        f"CloudPilot support ({visit.staff_login})",
        visit_until=visit.expires_at,
    )
    db.rollback()  # nothing was changed, and nobody should wait for the row
    return user


def leave(db: Session, key: str | None) -> None:
    if key is None or not key.startswith(f"{SUPPORT_VISIT}_") or len(key) > 100:
        return
    found = _open_visit(db, digest(key))
    if found is not None:
        found[0].ended_at = _now()
    db.commit()


# ───────────────────────── telling ─────────────────────────
def tell(db: Session) -> None:
    """A mail to the owner who allowed it, once for each visit. A worker does it."""
    rows = db.execute(
        select(SupportVisit, User, Team)
        .join(SupportConsent, SupportConsent.id == SupportVisit.consent_id)
        .join(User, User.id == SupportConsent.given_by)
        .join(Team, Team.id == SupportVisit.team_id)
        .where(SupportVisit.opened_at.is_not(None), SupportVisit.told_at.is_(None))
        .with_for_update(of=SupportVisit, skip_locked=True)
        .limit(20)
    ).all()
    letters = []
    for visit, giver, team in rows:
        visit.told_at = _now()
        message = {
            "title": f"CloudPilot's support looks at {team.name}",
            "text": f"{visit.staff_login} opened your pages, because: {visit.reason}\n\nThey can "
            "read and not change anything, for half an hour at most. You can end it at any time.",
            "url": f"{settings.frontend_url}/team/{team.id}#support",
        }
        letters.append((giver.email, message))
    db.commit()
    for address, message in letters:
        if not address or not settings.smtp_host:
            continue
        try:
            mail(address, message, "You get this because you allowed support to look.")
        except NotSentError as exc:
            logger.warning("support_mail_not_sent", extra={"context": {"why": str(exc)}})
