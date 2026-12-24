"""Finding an environment and what belongs to it, for every module that works with one."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import Conflict, NotFound
from app.core.permissions import Permission, require
from app.models import (
    AWSAccount,
    Deployment,
    DeploymentStep,
    Environment,
    EnvironmentDomain,
    EnvironmentVariable,
    Project,
    Server,
    User,
)
from app.models.deployment import IN_PROGRESS
from app.modules.previews import schemas as previews


def environment_for(
    db: Session, environment_id: uuid.UUID, user: User, permission: Permission = "view"
) -> tuple[Environment, Project]:
    environment = db.get(Environment, environment_id)
    project = db.get(Project, environment.project_id) if environment else None
    if environment is None or project is None or environment.archived_at is not None:
        raise NotFound("Environment not found.")
    require(
        db,
        user,
        project.team_id,
        permission,
        project_id=project.id,
        environment=environment,
    )
    return environment, project


def not_a_copy(environment: Environment) -> None:
    if environment.preview_of_id is not None:
        raise Conflict(
            f"{environment.name} is the copy for a pull request. It takes its settings and "
            "variables from the environment it was made from; change them there."
        )


def account_of(db: Session, environment: Environment) -> AWSAccount | None:
    return db.get(AWSAccount, environment.aws_account_id) if environment.aws_account_id else None


def server_of(db: Session, environment: Environment) -> Server | None:
    return db.get(Server, environment.server_id) if environment.server_id else None


def environment_tags(environment: Environment) -> dict[str, str]:
    return {
        "cloudpilot:environment-id": str(environment.id),
        "cloudpilot:project-id": str(environment.project_id),
        "cloudpilot:managed-by": "cloudpilot",
    }


def record(
    db: Session,
    project: Project,
    environment: Environment,
    user: User,
    request: Request | None,
    action: str,
    details: dict[str, Any],
) -> None:
    audit.record(
        db,
        team_id=project.team_id,
        action=action,
        target_type="environment",
        target_id=environment.id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={"environment": environment.name, **details},
    )


def live_deployment(db: Session, environment_id: uuid.UUID) -> Deployment | None:
    """What answers visitors now: the last successful deployment that was not destroyed since."""
    last = db.scalar(
        select(Deployment)
        .where(
            Deployment.environment_id == environment_id,
            Deployment.status.in_(["SUCCESS", "DESTROYED"]),
        )
        .order_by(Deployment.created_at.desc(), Deployment.id.desc())
        .limit(1)
    )
    return last if last is not None and last.status == "SUCCESS" else None


def addresses_of(live: Deployment | None) -> dict[str, str]:
    """Services that have an address of their own, next to the one of the application."""
    found = ((live.outputs if live else None) or {}).get("addresses") or {}
    return {name: str(place["url"]) for name, place in sorted(found.items())}


def design_source(db: Session, environment: Environment) -> Deployment | None:
    """The release whose design new code follows: the one that runs, or for the first release of a
    pull request's copy the one of the environment it was made from."""
    live = live_deployment(db, environment.id)
    if live is None and environment.preview_of_id is not None:
        return live_deployment(db, environment.preview_of_id)
    return live


def base_of(db: Session, environment: Environment) -> Environment:
    """Whose variables and secret it uses: its own, or those of the one it is a copy of."""
    if environment.preview_of_id is None:
        return environment
    return db.get_one(Environment, environment.preview_of_id)


def variables_in_use(db: Session, environment: Environment) -> list[EnvironmentVariable]:
    """A copy for a pull request gets secrets only where an admin allowed it."""
    base = base_of(db, environment)
    rows = variables_of(db, base.id)
    if base is environment or previews.stored(base.previews).with_secrets:
        return rows
    return [row for row in rows if row.kind == "plain"]


def applied_deployment(db: Session, environment_id: uuid.UUID) -> Deployment | None:
    """The newest deployment that changed AWS, or tried to: while there is one that was not
    destroyed, infrastructure may exist."""
    last = db.scalar(
        select(Deployment)
        .join(DeploymentStep, DeploymentStep.deployment_id == Deployment.id)
        .where(
            Deployment.environment_id == environment_id,
            DeploymentStep.step_type == "APPLY",
            DeploymentStep.started_at.is_not(None),
        )
        .order_by(Deployment.created_at.desc(), Deployment.id.desc())
        .limit(1)
    )
    return last if last is not None and last.status != "DESTROYED" else None


def in_progress(db: Session, environment_id: uuid.UUID) -> Deployment | None:
    return db.scalar(
        select(Deployment).where(
            Deployment.environment_id == environment_id, Deployment.status.in_(IN_PROGRESS)
        )
    )


def variables_of(db: Session, environment_id: uuid.UUID) -> list[EnvironmentVariable]:
    return list(
        db.scalars(
            select(EnvironmentVariable)
            .where(EnvironmentVariable.environment_id == environment_id)
            .order_by(EnvironmentVariable.name)
        )
    )


def domain_of(db: Session, environment_id: uuid.UUID) -> EnvironmentDomain | None:
    return db.scalar(
        select(EnvironmentDomain).where(EnvironmentDomain.environment_id == environment_id)
    )
