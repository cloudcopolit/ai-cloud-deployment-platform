"""Where an environment runs: in one AWS account or on one server of the team."""

from __future__ import annotations

import uuid

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.errors import BadRequest, Conflict, NotFound
from app.models import (
    AWSAccount,
    Environment,
    EnvironmentServer,
    EnvironmentVariable,
    Project,
    Server,
)
from app.modules.clients.lookup import fits
from app.modules.environments.lookup import applied_deployment, domain_of, in_progress
from app.servers import fleet
from app.servers.facts import Facts
from app.servers.plan import FIRST_PORT


def _account(db: Session, account_id: uuid.UUID, project: Project) -> AWSAccount:
    account = db.get(AWSAccount, account_id, with_for_update={"read": True})
    if account is None or account.team_id != project.team_id:
        raise NotFound("AWS account not found.")
    fits(project, account)
    return account


def _server(db: Session, server_id: uuid.UUID, project: Project) -> Server:
    server = db.get(Server, server_id, with_for_update=True)  # one port is given out at a time
    if server is None or server.team_id != project.team_id or server.status == "REVOKED":
        raise NotFound("Server not found.")
    fits(project, server)
    return server


def _free_port(db: Session, server: Server, first: int = FIRST_PORT) -> int:
    """The first port neither another environment nor another program uses."""
    ports = select(Environment.server_port, Environment.bridge_port)
    rows = db.execute(ports.where(Environment.server_id == server.id))
    taken = {port for row in rows for port in row}
    if server.facts:
        taken |= {listener.port for listener in Facts.model_validate(server.facts).listeners}
    return next(port for port in range(first, 65536) if port not in taken)


def move(
    db: Session,
    environment: Environment,
    project: Project,
    *,
    aws_account_id: uuid.UUID | None,
    server_id: uuid.UUID | None,
) -> str | None:
    """Returns the name of what changed, for the audit log. The caller commits."""
    if aws_account_id and server_id:
        raise BadRequest("Choose an AWS account or a server, not both.")
    account = _account(db, aws_account_id, project) if aws_account_id else None
    server = _server(db, server_id, project) if server_id else None
    here = (environment.aws_account_id, environment.server_id)
    if (account, server) == (None, None) or (aws_account_id, server_id) == here:
        return None
    if here != (None, None):
        if environment.secret_arn or applied_deployment(db, environment.id):
            raise Conflict(
                "This environment already has resources where it is. Destroy it first, or create "
                "another environment for the other place."
            )
        if in_progress(db, environment.id) or domain_of(db, environment.id):
            raise Conflict("Finish the running deployment and remove the domain first.")
    environment.aws_account_id = account.id if account else None
    environment.server_id = server.id if server else None
    environment.server_port = _free_port(db, server) if server else None
    environment.bridge_port = None  # the servers next to it are chosen for the new place
    db.execute(delete(EnvironmentServer).where(EnvironmentServer.environment_id == environment.id))
    # sealed for the server it leaves: nobody else can open them
    db.execute(
        update(EnvironmentVariable)
        .where(EnvironmentVariable.environment_id == environment.id)
        .values(sealed_value=None)
    )
    return "server_id" if server else "aws_account_id"


def spread(
    db: Session, environment: Environment, project: Project, wanted: list[uuid.UUID]
) -> bool:
    """Which other servers run copies as well, from the next deployment on. True when that is a
    change. The caller commits."""
    before = {server.id for server in fleet.others_of(db, environment.id)}
    if set(wanted) == before:
        return False
    if environment.server_id is None:
        raise BadRequest("Only an environment on a server of the team can have more servers.")
    if environment.server_id in wanted:
        raise BadRequest("The main server of this environment runs copies already.")
    if len(set(wanted)) > fleet.MOST_OTHERS:
        raise BadRequest(f"An environment can have up to {fleet.MOST_OTHERS} servers more.")
    main = _server(db, environment.server_id, project)
    db.execute(delete(EnvironmentServer).where(EnvironmentServer.environment_id == environment.id))
    for server_id in dict.fromkeys(wanted):
        server = _server(db, server_id, project)
        db.add(
            EnvironmentServer(id=uuid.uuid4(), environment_id=environment.id, server_id=server.id)
        )
    if wanted and environment.bridge_port is None:
        environment.bridge_port = _free_port(db, main, fleet.FIRST_PORT)
    db.flush()
    return True
