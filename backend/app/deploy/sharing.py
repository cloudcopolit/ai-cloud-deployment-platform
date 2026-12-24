"""Environments that live in the network of another one (ADR-092). A network of its own takes a new
environment thirteen of its seventeen minutes and $19 a month for the load balancer; a guest brings
only what is its own, behind a door that was made in advance.

The first development environment of an AWS account makes a network with doors. Later ones, and the
copies for pull requests, move in while there are doors left. Production starts with its own."""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.errors import Conflict
from app.models import AWSAccount, Environment, NetworkGuest, Project
from app.modules.environments.lookup import applied_deployment, live_deployment
from app.modules.environments.settings import EnvironmentSettings

DOORS = 6  # an account may have 25 ways in from CloudFront; three networks keep room for others
MOST_HOSTS = 3


@dataclass
class Place:
    """Where an environment lives, as the stack is told."""

    host: Environment | None = None
    inside: dict[str, Any] | None = None
    doors: int = 0
    taken: dict[str, int] = field(default_factory=dict)  # doors to take with this plan

    def variables(self) -> dict[str, Any]:
        return {"inside": self.inside, "doors": self.doors}


def behind_a_door(services: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """The services that listen on the load balancer, as the stack counts them."""
    return sorted(
        name
        for name, s in services.items()
        if s.get("port") is not None
        and not s.get("job")
        and (not s.get("wired") or s.get("path") is not None)
    )


def host_of(db: Session, environment_id: uuid.UUID) -> Environment | None:
    return db.scalar(
        select(Environment)
        .join(NetworkGuest, NetworkGuest.host_id == Environment.id)
        .where(NetworkGuest.environment_id == environment_id, NetworkGuest.left_at.is_(None))
        .limit(1)
    )


def guests_of(db: Session, environment_id: uuid.UUID) -> list[tuple[Environment, Project]]:
    """Who lives in its network now, or planned to."""
    ids = select(NetworkGuest.environment_id).where(
        NetworkGuest.host_id == environment_id, NetworkGuest.left_at.is_(None)
    )
    rows = db.execute(
        select(Environment, Project)
        .join(Project, Project.id == Environment.project_id)
        .where(Environment.id.in_(ids))
        .order_by(Project.name, Environment.name)
    )
    return [(environment, project) for environment, project in rows]


def nobody_else_there(db: Session, environment: Environment) -> None:
    """Before a network goes, or leaves our hands."""
    if guests := guests_of(db, environment.id):
        names = ", ".join(f"{p.name} / {e.name}" for e, p in guests[:5])
        more = f" and {len(guests) - 5} more" if len(guests) > 5 else ""
        raise Conflict(
            f"Others live in the network of {environment.name}: {names}{more}. Destroy them first, "
            "or keep this one."
        )


def find(
    db: Session,
    environment: Environment,
    project: Project,
    account: AWSAccount,
    settings: EnvironmentSettings,
    services: Mapping[str, Mapping[str, Any]],
) -> Place:
    """Where it lives, or would. Nothing is taken yet. An environment that was applied never moves:
    everything in it would be made again."""
    names = behind_a_door(services)
    applied = applied_deployment(db, environment.id)
    if host := host_of(db, environment.id):
        place = _with(db, environment, host, names)
        if place is None:
            raise Conflict(
                f"The network of {host.name}, where this environment lives, has no way in left for "
                "another service. Give the environment a network of its own: destroy it, change "
                "“Network” in its settings, and deploy again."
            )
        return place
    if applied is not None:
        earlier = (applied.config or {}).get("variables") or {}
        return Place(doors=int(earlier.get("doors") or 0))
    alone = settings.network == "own" and environment.preview_of_id is None
    # many containers are half of a network by themselves
    if alone or not names or any(s.get("wired") for s in services.values()):
        return Place()
    hosts = _hosts(db, environment, project, account)
    for host in hosts:
        if place := _with(db, environment, host, names):
            return place
    offers = environment.preview_of_id is None and len(hosts) < MOST_HOSTS
    return Place(doors=DOORS if offers else 0)


def take(db: Session, environment: Environment, place: Place) -> None:
    for service, door in place.taken.items():
        assert place.host is not None  # noqa: S101 - doors belong to somebody
        db.add(
            NetworkGuest(
                environment_id=environment.id, host_id=place.host.id, door=door, service=service
            )
        )


def leave(db: Session, environment_id: uuid.UUID) -> None:
    """Its doors are free again. The caller commits."""
    db.execute(
        update(NetworkGuest)
        .where(NetworkGuest.environment_id == environment_id, NetworkGuest.left_at.is_(None))
        .values(left_at=datetime.now(UTC))
    )


def _hosts(
    db: Session, environment: Environment, project: Project, account: AWSAccount
) -> Sequence[Environment]:
    """Environments whose network is open to this one: a copy moves in with the one it copies, the
    others with somebody of the same client in the same account."""
    if environment.preview_of_id is not None:
        base = db.get_one(Environment, environment.preview_of_id)
        return [host_of(db, base.id) or base]
    rows = db.scalars(
        select(Environment)
        .join(Project, Project.id == Environment.project_id)
        .where(
            Environment.aws_account_id == account.id,
            Environment.id != environment.id,
            Environment.archived_at.is_(None),
            Environment.preview_of_id.is_(None),
            Environment.restricted.is_(False),
            Project.team_id == project.team_id,
            Project.client_id.is_not_distinct_from(project.client_id),
        )
        .order_by(Environment.created_at, Environment.id)
    )
    return [row for row in rows if _open_network(db, row, account)]


def _open_network(db: Session, host: Environment, account: AWSAccount) -> dict[str, Any] | None:
    live = live_deployment(db, host.id)
    if live is None or (live.config or {}).get("variables", {}).get("region") != (
        account.default_region
    ):
        return None
    found: dict[str, Any] | None = (live.outputs or {}).get("for_guests")
    return found


def _with(
    db: Session, environment: Environment, host: Environment, names: Sequence[str]
) -> Place | None:
    """A place at this host, with the doors the environment has already."""
    live = live_deployment(db, host.id)
    network = ((live.outputs if live else None) or {}).get("for_guests")
    if network is None:
        return None
    rows = db.scalars(
        select(NetworkGuest)
        .where(NetworkGuest.host_id == host.id, NetworkGuest.left_at.is_(None))
        .with_for_update()
    ).all()
    mine = {row.service: row.door for row in rows if row.environment_id == environment.id}
    free = sorted({int(n) for n in network["doors"]} - {row.door for row in rows})
    new = [name for name in names if name not in mine]
    if len(new) > len(free):
        return None
    taken = dict(zip(new, free, strict=False))
    doors = {name: network["doors"][str((mine | taken)[name])] for name in names}
    return Place(host=host, inside={**network, "doors": doors}, taken=taken)
