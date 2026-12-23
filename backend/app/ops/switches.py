"""Turning a part of CloudPilot off, for everybody or for some teams."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BadRequest
from app.core.switches import MEANINGS, Part
from app.models import StaffUser, Switch, Team
from app.ops.permissions import require
from app.ops.record import record
from app.ops.schemas import SwitchRead, SwitchSet, TeamName


def list_switches(db: Session, staff: StaffUser) -> list[SwitchRead]:
    require(staff, "platform")
    rows = {
        switch.key: (switch, login)
        for switch, login in db.execute(
            select(Switch, StaffUser.github_login).join(
                StaffUser, StaffUser.id == Switch.changed_by
            )
        )
    }
    named = {uuid.UUID(id_) for switch, _ in rows.values() for id_ in switch.except_teams}
    names = {t.id: t.name for t in db.scalars(select(Team).where(Team.id.in_(named)))}
    found = []
    for key, meaning in MEANINGS.items():
        switch, login = rows.get(key, (None, None))
        teams = [uuid.UUID(id_) for id_ in switch.except_teams] if switch else []
        found.append(
            SwitchRead(
                key=key,
                name=meaning.name,
                when_off=meaning.when_off,
                on=switch.on if switch else True,
                except_teams=[TeamName(id=id_, name=names.get(id_, "?")) for id_ in teams],
                note=switch.note if switch else None,
                changed_by=login,
                changed_at=switch.changed_at if switch else None,
            )
        )
    return found


def set_switch(db: Session, staff: StaffUser, key: Part, data: SwitchSet) -> None:
    require(staff, "switches")
    wanted = set(data.except_teams)
    known = set(db.scalars(select(Team.id).where(Team.id.in_(wanted)))) if wanted else set()
    if unknown := wanted - known:
        raise BadRequest(
            "Some of these teams do not exist.", details={"teams": sorted(map(str, unknown))}
        )
    switch = db.get(Switch, key, with_for_update=True)
    before = switch.on if switch else True
    if switch is None:
        switch = Switch(key=key)
        db.add(switch)
    switch.on, switch.note = data.on, data.note or None
    switch.except_teams = sorted(map(str, wanted))
    switch.changed_by, switch.changed_at = staff.id, datetime.now(UTC)
    db.flush()
    record(
        db,
        staff,
        "SWITCH_SET",
        "switch",
        key,
        reason=data.reason,
        details={"before": before, "on": data.on, "except_teams": switch.except_teams},
    )
    db.commit()
