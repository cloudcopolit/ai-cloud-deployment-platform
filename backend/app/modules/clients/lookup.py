"""Whom something belongs to, and that the things of two clients do not mix (ADR-088)."""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from fastapi import Request
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import Conflict, NotFound
from app.core.permissions import require
from app.models import (
    AWSAccount,
    Client,
    Environment,
    EnvironmentServer,
    Project,
    Server,
    User,
)


def client_of(db: Session, team_id: uuid.UUID, client_id: uuid.UUID) -> Client:
    """A client that something can be given to. It stays until the caller commits."""
    client = db.get(Client, client_id, with_for_update={"read": True})
    if client is None or client.team_id != team_id or client.archived_at is not None:
        raise NotFound("Client not found.")
    return client


def fits(project: Project, place: AWSAccount | Server) -> None:
    """An account or server of one client takes nothing of another, and nothing of the team."""
    if place.client_id is not None and place.client_id != project.client_id:
        raise Conflict(
            "This place belongs to another client. Choose one of this project's client, or one "
            "that belongs to nobody."
        )


def _name(place: AWSAccount | Server) -> str:
    return place.name if isinstance(place, Server) else f"AWS account {place.aws_account_id}"


def _record(
    db: Session,
    user: User,
    request: Request | None,
    what: Project | AWSAccount | Server,
    client: Client | None,
) -> None:
    kind = {Project: "project", AWSAccount: "aws_account", Server: "server"}[type(what)]
    audit.record(
        db,
        team_id=what.team_id,
        action="CLIENT_ASSIGNED",
        target_type=kind,
        target_id=what.id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={
            "what": what.name if isinstance(what, Project) else _name(what),
            "client": client.name if client else None,
        },
    )


def _there(db: Session, project_id: uuid.UUID) -> Sequence[AWSAccount | Server]:
    """Every place where something of this project is, or will be with the next deployment."""
    mine = select(Environment.id).where(
        Environment.project_id == project_id, Environment.archived_at.is_(None)
    )
    accounts = db.scalars(
        select(AWSAccount).where(
            AWSAccount.id.in_(select(Environment.aws_account_id).where(Environment.id.in_(mine)))
        )
    ).all()
    helps = select(EnvironmentServer.server_id).where(EnvironmentServer.environment_id.in_(mine))
    servers = db.scalars(
        select(Server).where(
            or_(
                Server.id.in_(select(Environment.server_id).where(Environment.id.in_(mine))),
                Server.id.in_(helps),
            )
        )
    ).all()
    return [*accounts, *servers]


def give_project(
    db: Session,
    project: Project,
    client_id: uuid.UUID | None,
    user: User,
    request: Request | None = None,
) -> None:
    """The caller commits. It takes somebody who may change the team's projects, not only this
    one: people of the client it goes to will see it, and those of the one before will not."""
    require(db, user, project.team_id, "environments")
    client = client_of(db, project.team_id, client_id) if client_id else None
    for place in _there(db, project.id):
        if place.client_id is not None and place.client_id != client_id:
            raise Conflict(
                f"This project runs on {_name(place)}, which belongs to another client. Move or "
                "destroy that environment first, or change whom the place belongs to."
            )
    project.client_id = client_id
    _record(db, user, request, project, client)


def give_place(
    db: Session,
    place: AWSAccount | Server,
    client_id: uuid.UUID | None,
    user: User,
    request: Request | None = None,
) -> None:
    """The caller commits."""
    client = client_of(db, place.team_id, client_id) if client_id else None
    if client is not None:
        db.refresh(place, with_for_update=True)
        here = Environment.aws_account_id == place.id
        if isinstance(place, Server):
            helps = select(EnvironmentServer.environment_id).where(
                EnvironmentServer.server_id == place.id
            )
            here = or_(Environment.server_id == place.id, Environment.id.in_(helps))
        others = db.scalars(
            select(Project.name)
            .join(Environment, Environment.project_id == Project.id)
            .where(
                here,
                Environment.archived_at.is_(None),
                Project.client_id.is_distinct_from(client.id),
            )
            .distinct()
            .order_by(Project.name)
        ).all()
        if others:
            raise Conflict(
                f"{', '.join(others)} runs there too, and does not belong to {client.name}.",
                details={"projects": list(others)},
            )
    place.client_id = client_id
    _record(db, user, request, place, client)
