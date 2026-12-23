"""What somebody needs who looks after a project from now on: where the code is, where everything
runs, which values it takes, and what is left when nobody uses CloudPilot any more."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.permissions import access_to, get_project_for_user
from app.models import (
    ArchitectureVersion,
    Client,
    Commit,
    Environment,
    EnvironmentDomain,
    Repository,
    Team,
    User,
)
from app.modules.clients.schemas import (
    HandoverEnvironment,
    HandoverRead,
    HandoverRepository,
    HandoverVariable,
)
from app.modules.clients.service import place_of
from app.modules.environments.detach import kept_of
from app.modules.environments.lookup import (
    account_of,
    live_deployment,
    server_of,
    variables_in_use,
)


def _environment(db: Session, environment: Environment) -> HandoverEnvironment:
    live = live_deployment(db, environment.id)
    commit = db.get(Commit, live.commit_id) if live else None
    design = db.get(ArchitectureVersion, live.architecture_version_id) if live else None
    account, server = account_of(db, environment), server_of(db, environment)
    place = account or server
    domain = db.scalar(
        select(EnvironmentDomain.name).where(EnvironmentDomain.environment_id == environment.id)
    )
    return HandoverEnvironment(
        id=environment.id,
        name=environment.name,
        size=environment.size,
        url=(live.outputs or {}).get("url") if live else None,
        domain=domain,
        place=place_of(place) if place is not None else None,
        region=((live.config or {}).get("variables") or {}).get("region") if live else None,
        commit_sha=commit.sha if commit else None,
        released_at=live.completed_at if live else None,
        architecture_id=design.architecture_id if design else None,
        version_number=design.version_number if design else None,
        monthly_usd=(live.cost_estimate or {}).get("monthly_total") if live else None,
        variables=[
            HandoverVariable.model_validate(row) for row in variables_in_use(db, environment)
        ],
        kept=kept_of(db, environment) if live else [],
    )


def read_handover(db: Session, project_id: uuid.UUID, user: User) -> HandoverRead:
    project = get_project_for_user(db, user, project_id, "details")
    environments = db.scalars(
        select(Environment)
        .where(
            Environment.project_id == project.id,
            Environment.archived_at.is_(None),
            Environment.preview_of_id.is_(None),
        )
        .order_by(Environment.created_at)
    ).all()
    seen = [
        environment
        for environment in environments
        if "details"
        in access_to(
            db, user, project.team_id, project_id=project.id, environment=environment
        ).permissions
    ]
    repositories = db.scalars(
        select(Repository).where(Repository.project_id == project.id).order_by(Repository.name)
    )
    return HandoverRead(
        team=db.get_one(Team, project.team_id).name,
        client=db.get_one(Client, project.client_id).name if project.client_id else None,
        project=project.name,
        description=project.description,
        at=datetime.now(UTC),
        repositories=[HandoverRepository.model_validate(row) for row in repositories],
        environments=[_environment(db, environment) for environment in seen],
    )
