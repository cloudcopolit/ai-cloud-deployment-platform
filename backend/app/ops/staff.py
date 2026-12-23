"""Who is staff, what they did, and changes that need a second person.

``python -m app.ops.staff add <github login> SUPERADMIN`` on the server makes the first ones; in the
console a new superadmin needs a second person."""

from __future__ import annotations

import sys
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session, aliased

from app.core.errors import BadRequest, Conflict, Forbidden, NotFound
from app.db.session import SessionLocal
from app.models import StaffAuditLog, StaffChange, StaffUser, Team
from app.ops import customers
from app.ops.permissions import ROLES, StaffPermission, require
from app.ops.record import first_changed, record
from app.ops.schemas import (
    ChangeRead,
    LogCheck,
    Me,
    Outcome,
    StaffAdd,
    StaffChangeRole,
    StaffEntry,
    StaffLog,
    StaffRead,
)
from app.ops.session import end_sessions

CHANGE_WAITS = timedelta(days=7)
# who may ask for a change is also who may agree to somebody else's
CHANGE_NEEDS: dict[str, StaffPermission] = {
    "MAKE_SUPERADMIN": "staff",
    "PAUSE_PAYING_TEAM": "pause",
}


def _now() -> datetime:
    return datetime.now(UTC)


def me(staff: StaffUser) -> Me:
    return Me(
        id=staff.id,
        login=staff.github_login,
        name=staff.name,
        role=staff.role,
        permissions=sorted(ROLES[staff.role]),
    )


# ───────────────────────── a second person ─────────────────────────
def _ask(db: Session, staff: StaffUser, kind: str, payload: dict[str, str], reason: str) -> Outcome:
    waiting = db.scalar(
        select(StaffChange.id).where(
            StaffChange.kind == kind,
            StaffChange.payload == payload,
            StaffChange.status == "WAITING",
            StaffChange.expires_at > _now(),
        )
    )
    if waiting is not None:
        raise Conflict("Somebody asked for this already; it waits for a second person.")
    change = StaffChange(
        id=uuid.uuid4(),
        kind=kind,
        payload=payload,
        reason=reason,
        asked_by=staff.id,
        expires_at=_now() + CHANGE_WAITS,
    )
    db.add(change)
    db.flush()
    record(db, staff, "CHANGE_ASKED", "change", change.id, reason=reason, details={"kind": kind})
    db.commit()
    return Outcome(done=False, change_id=change.id)


def _text(db: Session, change: StaffChange) -> str:
    if change.kind == "MAKE_SUPERADMIN":
        return f"Make {change.payload['login']} a superadmin"
    team = db.get(Team, uuid.UUID(change.payload["team_id"]))
    return f"Pause the paying team {team.name if team else 'that is gone'}"


def list_changes(db: Session, staff: StaffUser) -> list[ChangeRead]:
    asked, decided = aliased(StaffUser), aliased(StaffUser)
    rows = db.execute(
        select(StaffChange, asked, decided)
        .join(asked, asked.id == StaffChange.asked_by)
        .outerjoin(decided, decided.id == StaffChange.decided_by)
        .order_by(StaffChange.created_at.desc())
        .limit(50)
    ).all()
    found = []
    for change, by, second in rows:
        late = change.status == "WAITING" and change.expires_at <= _now()
        status = "EXPIRED" if late else change.status
        allowed = CHANGE_NEEDS[change.kind] in ROLES[staff.role] and by.id != staff.id
        found.append(
            ChangeRead(
                id=change.id,
                kind=change.kind,
                text=_text(db, change),
                reason=change.reason,
                status=status,
                asked_by=by.github_login,
                decided_by=second.github_login if second else None,
                created_at=change.created_at,
                expires_at=change.expires_at,
                may_decide=status == "WAITING" and allowed,
            )
        )
    return found


def decide(db: Session, staff: StaffUser, change_id: uuid.UUID, agree: bool) -> None:
    change = db.scalar(select(StaffChange).where(StaffChange.id == change_id).with_for_update())
    if change is None:
        raise NotFound("Change not found.")
    require(staff, CHANGE_NEEDS[change.kind])
    if change.asked_by == staff.id:
        raise Forbidden("You asked for this. A second person has to agree.")
    if change.status != "WAITING" or change.expires_at <= _now():
        raise Conflict("This change does not wait for a decision any more.")
    change.status = "DONE" if agree else "REFUSED"
    change.decided_by, change.decided_at = staff.id, _now()
    record(
        db,
        staff,
        "CHANGE_AGREED" if agree else "CHANGE_REFUSED",
        "change",
        change.id,
        reason=change.reason,
        details={"kind": change.kind},
    )
    if agree and change.kind == "MAKE_SUPERADMIN":
        _set_role(db, staff, change.payload["login"], "SUPERADMIN", change.reason)
    elif agree:
        customers.pause_now(db, staff, uuid.UUID(change.payload["team_id"]), change.reason)
    db.commit()


def pause(db: Session, staff: StaffUser, team_id: uuid.UUID, reason: str) -> Outcome:
    """Stop new work of a team; of one that pays, together with a second person."""
    require(staff, "pause")
    if customers.is_paying(db, team_id):
        return _ask(db, staff, "PAUSE_PAYING_TEAM", {"team_id": str(team_id)}, reason)
    customers.pause_now(db, staff, team_id, reason)
    db.commit()
    return Outcome(done=True)


# ───────────────────────── staff ─────────────────────────
def list_staff(db: Session, staff: StaffUser) -> list[StaffRead]:
    require(staff, "staff")
    by = aliased(StaffUser)
    rows = db.execute(
        select(StaffUser, by.github_login)
        .outerjoin(by, by.id == StaffUser.added_by)
        .where(StaffUser.removed_at.is_(None))
        .order_by(StaffUser.github_login)
    )
    return [
        StaffRead(
            id=person.id,
            login=person.github_login,
            name=person.name,
            role=person.role,
            added_by=added_by,
            created_at=person.created_at,
            signed_in_at=person.signed_in_at,
        )
        for person, added_by in rows
    ]


def _set_role(
    db: Session, staff: StaffUser | None, login: str, role: str, reason: str | None
) -> None:
    """Add somebody, bring somebody back, or give another role. The caller commits."""
    login = login.lower()
    person = db.scalar(select(StaffUser).where(StaffUser.github_login == login))
    before = person.role if person is not None and person.removed_at is None else None
    if person is None:
        person = StaffUser(id=uuid.uuid4(), github_login=login, role=role)
        person.added_by = staff.id if staff else None
        db.add(person)
    else:
        # GitHub is asked again who this is, in case the name moved to somebody else meanwhile
        person.github_user_id = person.github_user_id if before else None
        person.role, person.removed_at = role, None
        end_sessions(db, person)
    db.flush()
    record(
        db,
        staff,
        "STAFF_ROLE_SET",
        "staff",
        person.id,
        reason=reason,
        details={"login": login, "before": before, "role": role},
    )


def add(db: Session, staff: StaffUser, data: StaffAdd) -> Outcome:
    require(staff, "staff")
    login = data.login.lower()
    there = db.scalar(
        select(StaffUser.id).where(StaffUser.github_login == login, StaffUser.removed_at.is_(None))
    )
    if there is not None:
        raise Conflict(f"{login} is on the list already.")
    if data.role == "SUPERADMIN":
        return _ask(db, staff, "MAKE_SUPERADMIN", {"login": login}, data.reason)
    _set_role(db, staff, login, data.role, data.reason)
    db.commit()
    return Outcome(done=True)


def _person(db: Session, staff: StaffUser, person_id: uuid.UUID) -> StaffUser:
    require(staff, "staff")
    person = db.get(StaffUser, person_id)
    if person is None or person.removed_at is not None:
        raise NotFound("Nobody of the staff has this id.")
    if person.id == staff.id:
        raise BadRequest("Somebody else has to change your own role.")
    return person


def _keep_a_superadmin(db: Session, person: StaffUser) -> None:
    others = db.scalar(
        select(func.count())
        .select_from(StaffUser)
        .where(
            StaffUser.role == "SUPERADMIN",
            StaffUser.removed_at.is_(None),
            StaffUser.id != person.id,
        )
    )
    if person.role == "SUPERADMIN" and not others:  # pragma: no cover - the one who asks is one
        raise Conflict("At least one superadmin has to stay.")


def change_role(
    db: Session, staff: StaffUser, person_id: uuid.UUID, data: StaffChangeRole
) -> Outcome:
    person = _person(db, staff, person_id)
    if data.role == "SUPERADMIN":
        return _ask(db, staff, "MAKE_SUPERADMIN", {"login": person.github_login}, data.reason)
    _keep_a_superadmin(db, person)
    _set_role(db, staff, person.github_login, data.role, data.reason)
    db.commit()
    return Outcome(done=True)


def remove(db: Session, staff: StaffUser, person_id: uuid.UUID, reason: str) -> None:
    person = _person(db, staff, person_id)
    _keep_a_superadmin(db, person)
    person.removed_at = _now()
    end_sessions(db, person)
    record(
        db,
        staff,
        "STAFF_REMOVED",
        "staff",
        person.id,
        reason=reason,
        details={"login": person.github_login},
    )
    db.commit()


# ───────────────────────── the log ─────────────────────────
def read_log(
    db: Session,
    staff: StaffUser,
    *,
    team_id: uuid.UUID | None = None,
    before: str | None = None,
    limit: int = 50,
) -> StaffLog:
    require(staff, "staff")
    query = (
        select(StaffAuditLog, StaffUser.github_login, Team.name)
        .outerjoin(StaffUser, StaffUser.id == StaffAuditLog.staff_id)
        .outerjoin(Team, Team.id == StaffAuditLog.team_id)
        .order_by(StaffAuditLog.created_at.desc(), StaffAuditLog.id.desc())
    )
    if team_id is not None:
        query = query.where(StaffAuditLog.team_id == team_id)
    if before:
        query = query.where(
            tuple_(StaffAuditLog.created_at, StaffAuditLog.id) < customers.position(before)
        )
    rows = db.execute(query.limit(limit + 1)).all()
    entries = [
        StaffEntry(
            id=row.id,
            created_at=row.created_at,
            staff=login,
            action=row.action,
            target_type=row.target_type,
            target_id=row.target_id,
            team_id=row.team_id,
            team_name=team,
            reason=row.reason,
            details=row.details,
        )
        for row, login, team in rows[:limit]
    ]
    last = entries[-1] if len(rows) > limit else None
    return StaffLog(
        entries=entries, next=f"{last.created_at.isoformat()}_{last.id}" if last else None
    )


def check_log(db: Session, staff: StaffUser) -> LogCheck:
    require(staff, "staff")
    changed = first_changed(db)
    return LogCheck(intact=changed is None, first_changed=changed)


# ───────────────────────── on the server ─────────────────────────
def main(arguments: list[str]) -> int:
    if len(arguments) != 3 or arguments[0] != "add" or arguments[2] not in ROLES:
        print(f"usage: python -m app.ops.staff add <github login> <{'|'.join(ROLES)}>")
        return 2
    with SessionLocal() as db:
        _set_role(db, None, arguments[1], arguments[2], "Added on the server's command line.")
        db.commit()
    print(f"{arguments[1].lower()} can sign in to the console as {arguments[2].lower()}.")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv[1:]))
