"""Parts of CloudPilot that staff can turn off during an incident, for everybody or for some teams
(ADR-057). A switch stops new work only: what runs at a customer goes on, and removing it always
works."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, get_args
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.errors import ServiceUnavailable
from app.models import Switch, Team

Part = Literal["analysis", "deployments", "delivery", "servers", "ai"]


@dataclass(frozen=True)
class Meaning:
    name: str
    when_off: str
    # what a customer reads when they ask for it
    message: str


MEANINGS: dict[Part, Meaning] = {
    "analysis": Meaning(
        "Analysis",
        "No repository is analyzed. Analyses that wait already still run.",
        "New analyses are paused for the moment.",
    ),
    "deployments": Meaning(
        "Deployments",
        "No plan is made or approved. What was approved already is still applied, and removing an "
        "environment still works.",
        "New deployments are paused for the moment. What runs keeps running.",
    ),
    "delivery": Meaning(
        "Delivery on push",
        "New commits wait, up to two hours. Deploying by hand still works.",
        "Automatic delivery is paused for the moment.",
    ),
    "servers": Meaning(
        "Customers' servers",
        "No server can be added. Servers that are connected go on working.",
        "Adding servers is paused for the moment.",
    ),
    "ai": Meaning(
        "Language models",
        "No model is called. Analysis and design go on with rules alone.",
        "",
    ),
}
assert set(MEANINGS) == set(get_args(Part))  # noqa: S101 - a mistake in this file


def is_on(db: Session, part: Part, team_id: UUID | None = None) -> bool:
    switch = db.get(Switch, part, populate_existing=True)
    if switch is None:
        return True
    return switch.on != (str(team_id) in switch.except_teams)


def require_on(db: Session, part: Part, team_id: UUID) -> None:
    if is_on(db, part, team_id):
        return
    switch = db.get_one(Switch, part)
    message = " ".join(filter(None, (MEANINGS[part].message, switch.note)))
    raise ServiceUnavailable(message, details={"switch": part})


def is_paused(db: Session, team_id: UUID) -> bool:
    """New work of this team waits: staff stopped it, or an invoice is late."""
    waits = or_(Team.paused_at.is_not(None), Team.unpaid_since.is_not(None))
    return db.scalar(select(Team.id).where(Team.id == team_id, waits)) is not None
