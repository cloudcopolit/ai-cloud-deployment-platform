"""The clients of a team, and what belongs to each."""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import Conflict, NotFound
from app.core.permissions import Permission, require
from app.deploy.live import live_deployments
from app.models import (
    Alert,
    AWSAccount,
    Client,
    Environment,
    Project,
    Server,
    TeamInvitation,
    TeamMember,
    UsageDay,
    User,
)
from app.modules.billing import clock
from app.modules.billing.usage import month_of
from app.modules.clients.schemas import (
    ClientCreate,
    ClientPlace,
    ClientProject,
    ClientRead,
    ClientUpdate,
)

MOST_PER_TEAM = 200


def for_team(db: Session, client_id: uuid.UUID, user: User, permission: Permission) -> Client:
    """A client, for people of the whole team."""
    client = db.get(Client, client_id)
    if client is None:
        raise NotFound("Client not found.")
    require(db, user, client.team_id, permission)
    return client


def place_of(place: AWSAccount | Server) -> ClientPlace:
    if isinstance(place, Server):
        return ClientPlace(kind="server", id=place.id, name=place.name)
    return ClientPlace(kind="aws", id=place.id, name=place.aws_account_id)


def _read_all(db: Session, clients: list[Client]) -> list[ClientRead]:
    """With a fixed number of queries, however many clients there are."""
    ids = [client.id for client in clients]
    projects: dict[uuid.UUID, list[ClientProject]] = defaultdict(list)
    of_project: dict[uuid.UUID, uuid.UUID] = {}
    for project in db.scalars(
        select(Project)
        .where(Project.client_id.in_(ids), Project.status == "ACTIVE")
        .order_by(Project.name)
    ):
        assert project.client_id is not None  # noqa: S101 - asked for above
        projects[project.client_id].append(ClientProject.model_validate(project))
        of_project[project.id] = project.client_id
    places: dict[uuid.UUID | None, list[ClientPlace]] = defaultdict(list)
    for account in db.scalars(
        select(AWSAccount).where(AWSAccount.client_id.in_(ids), AWSAccount.status != "DISCONNECTED")
    ):
        places[account.client_id].append(place_of(account))
    for server in db.scalars(
        select(Server).where(Server.client_id.in_(ids), Server.status != "REVOKED")
    ):
        places[server.client_id].append(place_of(server))
    people = dict(
        db.execute(
            select(TeamMember.client_id, func.count())
            .where(TeamMember.client_id.in_(ids))
            .group_by(TeamMember.client_id)
        ).all()
    )
    live = live_deployments()
    running: dict[uuid.UUID, int] = defaultdict(int)
    for project_id, count in db.execute(
        select(live.c.project_id, func.count())
        .where(live.c.project_id.in_(of_project))
        .group_by(live.c.project_id)
    ):
        running[of_project[project_id]] += count
    alerts: dict[uuid.UUID, int] = defaultdict(int)
    for project_id, count in db.execute(
        select(Environment.project_id, func.count())
        .join(Alert, Alert.environment_id == Environment.id)
        .where(
            Environment.project_id.in_(of_project),
            Environment.archived_at.is_(None),
            Alert.status == "OPEN",
        )
        .group_by(Environment.project_id)
    ):
        alerts[of_project[project_id]] += count
    spent: dict[uuid.UUID, Decimal] = defaultdict(Decimal)
    first, last = month_of(clock.today())
    for project_id, usd in db.execute(
        select(Project.id, func.sum(UsageDay.quantity))
        .join(UsageDay, UsageDay.project_id == Project.id)
        .where(
            Project.id.in_(of_project),
            UsageDay.kind.in_(["ENVIRONMENT", "COPY"]),
            UsageDay.day.between(first, last),
        )
        .group_by(Project.id)
    ):
        spent[of_project[project_id]] += usd
    return [
        ClientRead(
            id=client.id,
            team_id=client.team_id,
            name=client.name,
            report_language=client.report_language,
            created_at=client.created_at,
            projects=projects[client.id],
            places=places[client.id],
            people=people.get(client.id, 0),
            running=running[client.id],
            open_alerts=alerts[client.id],
            aws_usd=round(spent[client.id], 2),
        )
        for client in clients
    ]


def list_clients(db: Session, team_id: uuid.UUID, user: User) -> list[ClientRead]:
    require(db, user, team_id, "team")
    clients = db.scalars(
        select(Client)
        .where(Client.team_id == team_id, Client.archived_at.is_(None))
        .order_by(func.lower(Client.name))
    ).all()
    return _read_all(db, list(clients))


def read_client(db: Session, client_id: uuid.UUID, user: User) -> ClientRead:
    return _read_all(db, [for_team(db, client_id, user, "team")])[0]


def _record(db: Session, client: Client, user: User, request: Request | None, action: str) -> None:
    audit.record(
        db,
        team_id=client.team_id,
        action=action,
        target_type="client",
        target_id=client.id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={"client": client.name, "report_language": client.report_language},
    )


def _save(db: Session) -> None:
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise Conflict("Your team has a client of this name already.") from None


def add_client(
    db: Session,
    team_id: uuid.UUID,
    user: User,
    data: ClientCreate,
    request: Request | None = None,
) -> ClientRead:
    require(db, user, team_id, "environments")
    there = select(func.count()).where(Client.team_id == team_id, Client.archived_at.is_(None))
    if (db.scalar(there) or 0) >= MOST_PER_TEAM:
        raise Conflict(f"A team can have up to {MOST_PER_TEAM} clients.")
    client = Client(id=uuid.uuid4(), team_id=team_id, created_by=user.id, **data.model_dump())
    db.add(client)
    _save(db)
    _record(db, client, user, request, "CLIENT_ADDED")
    db.commit()
    return _read_all(db, [client])[0]


def change_client(
    db: Session,
    client_id: uuid.UUID,
    user: User,
    data: ClientUpdate,
    request: Request | None = None,
) -> ClientRead:
    client = for_team(db, client_id, user, "environments")
    if client.archived_at is not None:
        raise NotFound("Client not found.")
    changes = data.model_dump(exclude_none=True)
    if changes:
        for name, value in changes.items():
            setattr(client, name, value)
        _save(db)
        _record(db, client, user, request, "CLIENT_UPDATED")
        db.commit()
    return _read_all(db, [client])[0]


def archive_client(
    db: Session, client_id: uuid.UUID, user: User, request: Request | None = None
) -> None:
    """Only one that nothing belongs to: people would otherwise be left without a client, and see
    nothing or everything."""
    client = for_team(db, client_id, user, "environments")
    db.refresh(client, with_for_update=True)
    if client.archived_at is not None:
        return
    read = _read_all(db, [client])[0]
    waiting = db.scalar(
        select(func.count()).where(
            TeamInvitation.client_id == client.id,
            TeamInvitation.accepted_at.is_(None),
            TeamInvitation.revoked_at.is_(None),
            TeamInvitation.expires_at > datetime.now(UTC),
        )
    )
    left = {
        "projects": len(read.projects),
        "places": len(read.places),
        "people": read.people,
        "invitations": waiting or 0,
    }
    if any(left.values()):
        raise Conflict(
            "Something still belongs to this client. Give its projects, accounts and servers to "
            "somebody else, and remove its people and invitations first.",
            details=left,
        )
    client.archived_at = datetime.now(UTC)
    _record(db, client, user, request, "CLIENT_ARCHIVED")
    db.commit()
