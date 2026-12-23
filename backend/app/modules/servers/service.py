"""The team's own servers: adding one, how it is doing, and taking its access away."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import Request
from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import settings
from app.core.errors import Conflict, NotFound, ServiceUnavailable
from app.core.one_time_secrets import SERVER_JOIN, new_secret
from app.core.permissions import Permission, require
from app.core.switches import require_on
from app.models import Environment, EnvironmentServer, Project, Server, ServerWork, User
from app.modules.agent.install import can_install, newer_than
from app.modules.clients.lookup import client_of, give_place
from app.modules.servers.schemas import (
    InstallCommand,
    ServerCreate,
    ServerEnvironment,
    ServerRead,
    ServerUpdate,
)
from app.servers.facts import Facts, is_supported
from app.servers.names import is_public

JOIN_TTL = timedelta(minutes=30)
ONLINE_FOR = timedelta(seconds=75)
MOST_PER_TEAM = 50


def _server_for(db: Session, server_id: uuid.UUID, user: User, permission: Permission) -> Server:
    server = db.get(Server, server_id)
    if server is None:
        raise NotFound("Server not found.")
    require(db, user, server.team_id, permission)
    return server


def _problems(server: Server, facts: Facts | None) -> list[str]:
    if facts is None:
        return []
    found = []
    if not is_supported(facts):
        found.append(f"{facts.os_name} on {facts.arch} is not supported.")
    for port in (80, 443):
        if user := facts.used_by(port):
            found.append(f"Port {port} is used by {user}; domains need it.")
    return found


def _read(db: Session, server: Server) -> ServerRead:
    facts = Facts.model_validate(server.facts) if server.facts else None
    helps = select(EnvironmentServer.environment_id).where(EnvironmentServer.server_id == server.id)
    rows = db.execute(
        select(Environment, Project)
        .join(Project, Project.id == Environment.project_id)
        .where(
            or_(Environment.server_id == server.id, Environment.id.in_(helps)),
            Environment.archived_at.is_(None),
        )
        .order_by(Project.name, Environment.name)
    )
    seen = server.last_seen_at
    return ServerRead(
        id=server.id,
        name=server.name,
        client_id=server.client_id,
        status=server.status,
        online=server.status == "ACTIVE"
        and seen is not None
        and datetime.now(UTC) - seen < ONLINE_FOR,
        last_seen_at=seen,
        agent_version=server.agent_version,
        newer_agent=newer_than(server.agent_version),
        address=server.public_address,
        public=is_public(server.public_address),
        inner_address=server.inner_address,
        facts=facts,
        problems=_problems(server, facts),
        environments=[
            ServerEnvironment(
                id=e.id,
                name=e.name,
                project_id=p.id,
                project_name=p.name,
                main=e.server_id == server.id,
            )
            for e, p in rows
        ],
        created_at=server.created_at,
    )


def _record(
    db: Session, server: Server, user: User, request: Request | None, action: str, **details: object
) -> None:
    audit.record(
        db,
        team_id=server.team_id,
        action=action,
        target_type="server",
        target_id=server.id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={"server": server.name, **details},
    )


def _command(db: Session, server: Server) -> InstallCommand:
    """A new one-time key; an older one stops working. The caller commits before this is shown."""
    key, server.join_token_hash = new_secret(SERVER_JOIN)
    server.join_expires_at = datetime.now(UTC) + JOIN_TTL
    db.commit()
    db.refresh(server)
    api = settings.api_url.rstrip("/")
    by_hand = f"printf %s {key} | sudo ./cloudpilot-agent join --api {api}"
    return InstallCommand(
        server=_read(db, server),
        command=f"curl -fsSL {api}/agent/install.sh | sudo sh -s -- {key}"
        if can_install()
        else by_hand,
        by_hand=by_hand,
        expires_at=server.join_expires_at,
    )


def list_servers(db: Session, team_id: uuid.UUID, user: User) -> list[ServerRead]:
    require(db, user, team_id, "team")
    rows = db.scalars(
        select(Server)
        .where(Server.team_id == team_id, Server.status != "REVOKED")
        .order_by(Server.name, Server.id)
    )
    return [_read(db, server) for server in rows]


def get_server(db: Session, server_id: uuid.UUID, user: User) -> ServerRead:
    return _read(db, _server_for(db, server_id, user, "team"))


def add_server(
    db: Session, team_id: uuid.UUID, user: User, data: ServerCreate, request: Request | None = None
) -> InstallCommand:
    require(db, user, team_id, "connections")
    require_on(db, "servers", team_id)
    if not settings.agent_signing_public_key:
        raise ServiceUnavailable(
            "Servers are disabled: AGENT_SIGNING_PUBLIC_KEY is not configured on this installation."
        )
    if len(list_servers(db, team_id, user)) >= MOST_PER_TEAM:
        raise Conflict(f"A team can have up to {MOST_PER_TEAM} servers.")
    client = client_of(db, team_id, data.client_id) if data.client_id else None
    server = Server(
        id=uuid.uuid4(),
        team_id=team_id,
        client_id=client.id if client else None,
        name=data.name,
        created_by=user.id,
    )
    db.add(server)
    db.flush()
    _record(db, server, user, request, "SERVER_ADDED")
    return _command(db, server)


def new_command(
    db: Session, server_id: uuid.UUID, user: User, request: Request | None = None
) -> InstallCommand:
    """For a server that has not joined yet, or that was set up again."""
    server = _server_for(db, server_id, user, "connections")
    if server.status == "REVOKED":
        raise Conflict("This server was removed. Add it again.")
    _record(db, server, user, request, "SERVER_COMMAND_RENEWED")
    return _command(db, server)


def update_server(
    db: Session, server_id: uuid.UUID, user: User, data: ServerUpdate, request: Request | None
) -> ServerRead:
    server = _server_for(db, server_id, user, "connections")
    if data.name is not None:
        server.name = data.name
    if "address" in data.model_fields_set:
        server.address = str(data.address) if data.address else None
    if "inner_address" in data.model_fields_set:
        server.inner_address = str(data.inner_address) if data.inner_address else None
    if "client_id" in data.model_fields_set and data.client_id != server.client_id:
        give_place(db, server, data.client_id, user, request)
    if fields := sorted(data.model_fields_set - {"client_id"}):
        _record(db, server, user, request, "SERVER_CHANGED", fields=fields)
    db.commit()
    return _read(db, server)


def revoke_server(
    db: Session, server_id: uuid.UUID, user: User, request: Request | None = None
) -> None:
    """Its key stops working at once. What runs there goes on running; CloudPilot just has no
    way to it any more. Never refused: this is the emergency switch."""
    server = _server_for(db, server_id, user, "connections")
    server.status, server.revoked_at = "REVOKED", datetime.now(UTC)
    server.join_token_hash = server.join_expires_at = None
    db.execute(
        update(ServerWork)
        .where(ServerWork.server_id == server.id, ServerWork.status == "QUEUED")
        .values(status="WITHDRAWN")
    )
    # environments that ran copies on it go on without them from their next deployment
    db.execute(delete(EnvironmentServer).where(EnvironmentServer.server_id == server.id))
    _record(db, server, user, request, "SERVER_REMOVED")
    db.commit()
