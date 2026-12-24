"""An environment goes on without CloudPilot: nothing of it is changed or removed, and nothing of
it is looked after any more. It can come back as long as its account or server is connected
(ADR-073)."""

from __future__ import annotations

import uuid

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BadRequest, Conflict, NotFound
from app.core.permissions import get_project_for_user, require
from app.deploy import sharing
from app.models import AWSAccount, Environment, Project, Server, User
from app.modules.delivery import service as deliveries
from app.modules.environments.lookup import (
    account_of,
    applied_deployment,
    environment_for,
    in_progress,
    not_a_copy,
    record,
    server_of,
)
from app.modules.environments.schemas import DetachedRead
from app.modules.environments.service import put_away
from app.modules.teams.limits import check_environment


def kept_of(db: Session, environment: Environment) -> list[str]:
    """Where its owner finds what they need to go on alone."""
    if (server := server_of(db, environment)) is not None:
        return [
            f"Its containers go on running on {server.name}. The agent there no longer changes or "
            "removes them.",
        ]
    account = account_of(db, environment)
    found = []
    if account is not None:
        found.append(
            f"Everything stays in the AWS account {account.aws_account_id}, tagged "
            f"cloudpilot:environment-id = {environment.id}."
        )
        if account.state_bucket:
            found.append(
                f"The OpenTofu state is in the bucket {account.state_bucket}, under "
                f"environments/{environment.id}/."
            )
        found.append(
            "Leave the CloudPilot stack in that account while it runs: the roles of the "
            "application use a policy from it."
        )
    if environment.secret_arn:
        found.append(f"Its secret values stay in Secrets Manager: {environment.secret_arn}")
    return found


def _read(db: Session, environment: Environment) -> DetachedRead:
    return DetachedRead(
        id=environment.id,
        name=environment.name,
        detached_at=environment.detached_at,
        kept=kept_of(db, environment),
    )


def detach(
    db: Session, environment_id: uuid.UUID, user: User, name: str, request: Request | None = None
) -> DetachedRead:
    environment, project = environment_for(db, environment_id, user, "environments")
    not_a_copy(environment)
    if environment.protected:
        # lifting a protection is for owners, and this goes around it
        require(db, user, project.team_id, "own")
    if name != environment.name:
        raise BadRequest("Type the name of the environment to detach it.")
    if in_progress(db, environment.id):
        raise Conflict("A deployment is on its way. Wait for it, or stop it first.")
    if applied_deployment(db, environment.id) is None:
        raise Conflict("Nothing runs here. Remove the environment instead.")
    if environment.power != "ON":
        raise Conflict(
            "It sleeps now, and nobody would wake it any more. Turn its working hours off and wait "
            "until it runs."
        )
    sharing.nobody_else_there(db, environment)
    copies = select(Environment.id).where(
        Environment.preview_of_id == environment.id, Environment.archived_at.is_(None)
    )
    if db.scalar(copies.limit(1)) is not None:
        raise Conflict(
            "Pull requests still have copies of this environment. Turn them off; they are gone a "
            "few minutes later."
        )
    deliveries.stop(db, environment.id, "The environment was detached.")
    # it keeps its name, so that it can come back
    put_away(db, environment, name=environment.name)
    environment.detached_at = environment.archived_at
    record(db, project, environment, user, request, "ENVIRONMENT_DETACHED", {})
    db.commit()
    return _read(db, environment)


def list_detached(db: Session, project_id: uuid.UUID, user: User) -> list[DetachedRead]:
    project = get_project_for_user(db, user, project_id, "environments")
    rows = db.scalars(
        select(Environment)
        .where(Environment.project_id == project.id, Environment.detached_at.is_not(None))
        .order_by(Environment.detached_at.desc())
    )
    return [_read(db, row) for row in rows]


def attach(
    db: Session, environment_id: uuid.UUID, user: User, request: Request | None = None
) -> uuid.UUID:
    """Look after it again. The next plan compares what is there with what should be, so changes
    somebody made meanwhile show up before anything happens."""
    environment = db.get(Environment, environment_id, with_for_update=True)
    project = db.get(Project, environment.project_id) if environment else None
    if environment is None or project is None:
        raise NotFound("Environment not found.")
    require(db, user, project.team_id, "environments", project_id=project.id)
    if environment.detached_at is None:
        raise NotFound("Environment not found.")
    if not _is_reachable(db, environment):
        raise Conflict("Its AWS account or server is not connected any more. Connect it first.")
    check_environment(db, project.team_id, project.id, environment.size)
    environment.archived_at = environment.detached_at = None
    record(db, project, environment, user, request, "ENVIRONMENT_ATTACHED", {})
    db.commit()
    return environment.id


def _is_reachable(db: Session, environment: Environment) -> bool:
    if environment.server_id is not None:
        server = db.get(Server, environment.server_id)
        return server is not None and server.status == "ACTIVE"
    account = db.get(AWSAccount, environment.aws_account_id) if environment.aws_account_id else None
    return account is not None and account.status == "ACTIVE"
