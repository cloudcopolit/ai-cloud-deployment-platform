"""Where an environment runs: in one AWS account or on one server of the team."""

from __future__ import annotations

import uuid

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.errors import BadRequest, Conflict, NotFound
from app.models import AWSAccount, Environment, EnvironmentVariable, Project, Server
from app.modules.environments.lookup import applied_deployment, domain_of, in_progress
from app.servers.facts import Facts
from app.servers.plan import FIRST_PORT


def _account(db: Session, account_id: uuid.UUID, project: Project) -> AWSAccount:
    account = db.get(AWSAccount, account_id)
    if account is None or account.team_id != project.team_id:
        raise NotFound("AWS account not found.")
    return account


def _server(db: Session, server_id: uuid.UUID, project: Project) -> Server:
    server = db.get(Server, server_id, with_for_update=True)  # one port is given out at a time
    if server is None or server.team_id != project.team_id or server.status == "REVOKED":
        raise NotFound("Server not found.")
    return server


def _free_port(db: Session, server: Server) -> int:
    """The first port neither another environment nor another program uses."""
    taken = set(
        db.scalars(select(Environment.server_port).where(Environment.server_id == server.id))
    )
    if server.facts:
        taken |= {listener.port for listener in Facts.model_validate(server.facts).listeners}
    return next(port for port in range(FIRST_PORT, 65536) if port not in taken)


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
    # sealed for the server it leaves: nobody else can open them
    db.execute(
        update(EnvironmentVariable)
        .where(EnvironmentVariable.environment_id == environment.id)
        .values(sealed_value=None)
    )
    return "server_id" if server else "aws_account_id"
