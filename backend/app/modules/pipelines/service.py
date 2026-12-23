"""Pipelines that deploy without a stored key (ADR-069): an admin says which repository, on which
branch, may deploy to an environment, and GitHub or GitLab says who a run is. The run gets a key
for this one environment and one hour. It may ask for a deployment; whether that needs a person's
approval is the environment's rule, as for a push."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import settings
from app.core.errors import BadRequest, CloudPilotError, Forbidden, NotFound
from app.core.one_time_secrets import API_TOKEN, new_secret
from app.core.permissions import require
from app.integrations import ci_runs
from app.integrations.ci_runs import Run
from app.models import ApiToken, Environment, PipelineTrust, Project, Repository, User
from app.modules.environments.lookup import environment_for, not_a_copy
from app.modules.pipelines.schemas import (
    PipelineRepository,
    PipelineSignedIn,
    PipelineSignIn,
    PipelinesRead,
    TrustCreate,
    TrustRead,
)

MOST_TRUSTS = 10
LIVES = timedelta(hours=1)


def _alive(environment_id: uuid.UUID) -> list[object]:
    return [PipelineTrust.environment_id == environment_id, PipelineTrust.removed_at.is_(None)]


def _slug(name: str) -> str:
    """As the command line writes names (go/internal/cli/places.go)."""
    return "-".join(name.lower().split())


# ───────────────────────── who may ─────────────────────────
def read(db: Session, environment_id: uuid.UUID, user: User) -> PipelinesRead:
    environment, project = environment_for(db, environment_id, user)
    rows = db.execute(
        select(PipelineTrust, User)
        .join(User, User.id == PipelineTrust.created_by)
        .where(*_alive(environment.id))  # type: ignore[arg-type]
        .order_by(PipelineTrust.created_at)
    ).all()
    repositories = db.scalars(
        select(Repository).where(Repository.project_id == project.id).order_by(Repository.name)
    )
    return PipelinesRead(
        trusts=[_read(row, person) for row, person in rows],
        repositories=[
            PipelineRepository(
                id=r.id, host=r.host, name=f"{r.owner}/{r.name}", default_branch=r.default_branch
            )
            for r in repositories
        ],
        api_url=settings.api_url,
        reference=f"{_slug(project.name)}/{_slug(environment.name)}",
    )


def _read(row: PipelineTrust, person: User | None) -> TrustRead:
    return TrustRead(
        id=row.id,
        host=row.host,
        repository=row.repository,
        ref=row.ref,
        job_environment=row.job_environment,
        created_by_name=person.name if person else None,
        created_at=row.created_at,
        last_used_at=row.last_used_at,
    )


def add(
    db: Session,
    environment_id: uuid.UUID,
    user: User,
    data: TrustCreate,
    request: Request | None = None,
) -> TrustRead:
    environment, project = environment_for(db, environment_id, user, "environments")
    not_a_copy(environment)
    repository = db.get(Repository, data.repository_id)
    if repository is None or repository.project_id != project.id:
        raise NotFound("Repository not found.")
    there = db.scalars(select(PipelineTrust).where(*_alive(environment.id))).all()  # type: ignore[arg-type]
    if len(there) >= MOST_TRUSTS:
        raise BadRequest(f"{environment.name} trusts {len(there)} pipelines; remove one first.")
    row = PipelineTrust(
        environment_id=environment.id,
        host=repository.host,
        host_repository_id=repository.host_repository_id,
        repository=f"{repository.owner}/{repository.name}",
        ref=data.ref,
        job_environment=data.job_environment,
        created_by=user.id,
    )
    db.add(row)
    db.flush()
    _note(db, project, environment, "PIPELINE_TRUSTED", row, user, request)
    db.commit()
    db.refresh(row)
    return _read(row, user)


def remove(
    db: Session,
    environment_id: uuid.UUID,
    trust_id: uuid.UUID,
    user: User,
    request: Request | None = None,
) -> None:
    """Keys that runs got through it stop at once."""
    environment, project = environment_for(db, environment_id, user, "environments")
    row = db.get(PipelineTrust, trust_id)
    if row is None or row.environment_id != environment.id:
        raise NotFound("Pipeline not found.")
    if row.removed_at is None:
        row.removed_at = datetime.now(UTC)
        for key in db.scalars(
            select(ApiToken).where(
                ApiToken.environment_id == environment.id, ApiToken.revoked_at.is_(None)
            )
        ):
            key.revoked_at = row.removed_at
        _note(db, project, environment, "PIPELINE_NO_LONGER_TRUSTED", row, user, request)
    db.commit()


def _note(
    db: Session,
    project: Project,
    environment: Environment,
    action: str,
    row: PipelineTrust,
    user: User,
    request: Request | None,
    **more: object,
) -> None:
    audit.record(
        db,
        team_id=project.team_id,
        action=action,
        target_type="environment",
        target_id=environment.id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={
            "environment": environment.name,
            "repository": row.repository,
            "ref": row.ref,
            **more,
        },
    )


# ───────────────────────── a run signs in ─────────────────────────
def _fits(row: PipelineTrust, run: Run) -> bool:
    ref = run.ref.startswith(row.ref[:-1]) if row.ref.endswith("*") else run.ref == row.ref
    return ref and row.job_environment in {None, run.environment}


def _wanted(reference: str, project: Project, environment: Environment) -> bool:
    here = _slug(environment.name)
    return reference.lower() in {str(environment.id), here, f"{_slug(project.name)}/{here}"}


def sign_in(db: Session, data: PipelineSignIn, request: Request | None = None) -> PipelineSignedIn:
    run = ci_runs.who(data.token)
    rows = db.execute(
        select(PipelineTrust, Environment, Project)
        .join(Environment, Environment.id == PipelineTrust.environment_id)
        .join(Project, Project.id == Environment.project_id)
        .where(
            PipelineTrust.host == run.host,
            PipelineTrust.host_repository_id == run.repository_id,
            PipelineTrust.removed_at.is_(None),
            Environment.archived_at.is_(None),
            Project.status == "ACTIVE",
        )
        .order_by(PipelineTrust.created_at)
    ).all()
    found = [
        (row, environment, project)
        for row, environment, project in rows
        if _fits(row, run)
        and (data.environment is None or _wanted(data.environment, project, environment))
    ]
    if not found:
        where = f" to {data.environment}" if data.environment else ""
        job = f" with the environment {run.environment}" if run.environment else ""
        raise Forbidden(
            f"Nobody allowed {run.repository} to deploy{where} from {run.ref}{job}. An admin can "
            "do that on the page of the environment, under New code."
        )
    if len({environment.id for _, environment, _ in found}) > 1:
        raise BadRequest("This run may deploy to several environments. Name the one it is for.")
    row, environment, project = found[0]
    person = db.get_one(User, row.created_by)
    try:
        require(
            db, person, project.team_id, "deploy", project_id=project.id, environment=environment
        )
    except CloudPilotError:
        raise Forbidden(
            f"Whoever allowed this pipeline may no longer deploy to {environment.name}. Another "
            "admin has to allow it again."
        ) from None
    key, stored = new_secret(API_TOKEN)
    now = datetime.now(UTC)
    row.last_used_at = now
    token = ApiToken(
        team_id=project.team_id,
        user_id=person.id,
        environment_id=environment.id,
        name=f"Pipeline of {row.repository}"[:60],
        prefix=key[:10],
        token_hash=stored,
        scopes=["deploy", "read"],
        expires_at=now + LIVES,
    )
    db.add(token)
    about = {"run": run.run_id, "sha": run.sha, "started_by": run.actor}
    _note(db, project, environment, "PIPELINE_SIGNED_IN", row, person, request, **about)
    db.commit()
    return PipelineSignedIn(token=key, environment_id=environment.id, expires_at=token.expires_at)
