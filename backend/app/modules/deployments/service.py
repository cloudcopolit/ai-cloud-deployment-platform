"""Creating a deployment: a release, a promotion to another environment, or a rollback. All three
queue the same work and end at the same approval; nothing here changes AWS (ADR-029/036/041)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError
from cloudpilot_ai.architecture.web_app import eligibility
from cloudpilot_ai.automation import WEB_APP
from cloudpilot_ai.contracts import AnalysisReport
from fastapi import Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import BadRequest, Conflict, NotFound, UpstreamError
from app.core.permissions import get_project_for_user
from app.core.ratelimit import limit_team
from app.deploy import aws, build, preflight
from app.deploy.jobs import STEPS
from app.deploy.network import platform_cidrs
from app.deploy.recipe import recipe_for, release_command
from app.deploy.stack import RELEASE_VARIABLES, plain_values, stack_variables
from app.models import (
    ArchitectureVersion,
    AWSAccount,
    Commit,
    Deployment,
    DeploymentStep,
    Environment,
    EnvironmentVariable,
    Project,
    Repository,
    RepositoryAnalysis,
    User,
)
from app.modules.aws_accounts.access import customer_session, require_deploy
from app.modules.deployments.decisions import close
from app.modules.deployments.queries import deployment_for, read
from app.modules.deployments.schemas import (
    DeploymentCreateRequest,
    DeploymentRead,
    ImageSource,
    PromoteDeploymentRequest,
    RepositorySource,
    RollbackDeploymentRequest,
)
from app.modules.environments.service import (
    account_of,
    applied_deployment,
    config_fingerprint,
    domain_of,
    environment_for,
    in_progress,
    needed_variables,
    variables_of,
)
from app.modules.environments.settings import EnvironmentSettings, merged

UPLOAD_SECONDS = 3600


@dataclass(frozen=True)
class Version:
    """An architecture version and the analysis and commit it was designed from."""

    id: uuid.UUID
    repository_id: uuid.UUID
    commit: Commit
    plan: dict[str, Any]
    report: AnalysisReport


@dataclass(frozen=True)
class Target:
    """Where a release goes."""

    environment: Environment
    project: Project
    account: AWSAccount
    settings: EnvironmentSettings
    variables: list[EnvironmentVariable]


@dataclass(frozen=True)
class Release:
    """What is deployed. ``image`` is None until the build made it."""

    version: Version
    image: str | None
    recipe: dict[str, Any] | None = None
    upload_url: str | None = None
    release_command: str | None = None
    # stack values taken over from an earlier release instead of today's
    restored: dict[str, Any] | None = None
    fingerprint: str | None = None
    promoted_from: uuid.UUID | None = None
    rolled_back_from: uuid.UUID | None = None
    rollback_target: uuid.UUID | None = None


# ───────────────────────── input ─────────────────────────
def _version(db: Session, version_id: uuid.UUID, project: Project) -> Version:
    row = db.get(ArchitectureVersion, version_id)
    analysis = db.get(RepositoryAnalysis, row.source_analysis_id) if row else None
    repository = db.get(Repository, analysis.repository_id) if analysis else None
    commit = db.get(Commit, analysis.commit_id) if analysis else None
    if (
        row is None
        or analysis is None
        or commit is None
        or repository is None
        or repository.project_id != project.id  # another project's version: invisible
    ):
        raise NotFound("Architecture version not found.")
    return Version(
        id=row.id,
        repository_id=repository.id,
        commit=commit,
        plan=row.architecture_data or {},
        report=AnalysisReport.model_validate(analysis.analysis_data or {}, strict=False),
    )


def _checked_target(
    db: Session,
    environment: Environment,
    project: Project,
    version: Version,
    *,
    allow_missing: bool,
) -> Target:
    """The environment with everything it needs, or one answer listing all that is missing."""
    account = account_of(db, environment)
    settings = merged(environment.size, environment.settings, {})  # type: ignore[arg-type]
    variables = variables_of(db, environment.id)
    needed = needed_variables(version.report.model_dump(mode="json"))
    missing = sorted(needed - {v.name for v in variables})
    findings = [
        *preflight.check_architecture(version.plan),
        *preflight.check_account(account),
        *preflight.check_environment(settings, [] if allow_missing else missing),
    ]
    if findings or account is None:
        raise BadRequest(
            " ".join(f.message for f in findings),
            details=[{"code": f.code, "message": f.message} for f in findings],
        )
    return Target(environment, project, account, settings, variables)


def _service_name(version: Version) -> str:
    service = eligibility(version.report).service
    if service is None:  # the plan was made from an older analysis
        raise BadRequest("Analyze the repository and design the architecture again first.")
    return service.name


# ───────────────────────── image ─────────────────────────
def _from_repository(target: Target, version: Version, deployment_id: uuid.UUID) -> Release:
    """Reuse the image of the same recipe when the registry has it, or prepare the build."""
    name = _service_name(version)
    recipe = recipe_for(
        version.report,
        name,
        commit_sha=version.commit.sha,
        variables=plain_values(target.variables),
    )
    account = target.account
    repository = build.repository_name(str(target.project.id))
    session = customer_session(
        account,
        purpose="source",
        actions=["ecr:DescribeImages", "s3:PutObject"],
        resources=[
            f"arn:aws:ecr:{account.default_region}:{account.aws_account_id}:repository/{repository}",
            f"arn:aws:s3:::{account.state_bucket}/{build.source_key(str(deployment_id))}",
        ],
        duration_s=UPLOAD_SECONDS,
    )
    try:
        digest = build.image_digest(session, repository, recipe["tag"])
    except (ClientError, BotoCoreError) as exc:
        raise UpstreamError("AWS did not answer about the image registry.") from exc
    release = Release(
        version=version,
        image=None,
        recipe=recipe,
        release_command=release_command(version.report, name),
    )
    if digest is not None:
        registry = f"{account.aws_account_id}.dkr.ecr.{account.default_region}.amazonaws.com"
        return replace(release, image=f"{registry}/{repository}@{digest}")
    url = aws.upload_url(
        session, account.state_bucket or "", build.source_key(str(deployment_id)), UPLOAD_SECONDS
    )
    return replace(release, upload_url=url)


def _from_image(target: Target, version: Version, image: str) -> Release:
    account = target.account
    registry = f"{account.aws_account_id}.dkr.ecr.{account.default_region}.amazonaws.com/"
    if not image.startswith(registry):
        raise BadRequest(f"The image must be in this environment's own registry ({registry}…).")
    return Release(
        version=version,
        image=image,
        release_command=release_command(version.report, _service_name(version)),
    )


# ───────────────────────── queue ─────────────────────────
def _make_room(db: Session, environment: Environment) -> None:
    """One deployment at a time. A plan that only waits for a decision gives way to a newer one."""
    current = in_progress(db, environment.id)
    if current is None:
        return
    if current.status != "AWAITING_APPROVAL":
        raise Conflict(
            f"{environment.name} is being changed by another deployment; wait for it to finish.",
            details={"deployment_id": str(current.id), "status": current.status},
        )
    close(db, current, code="SUPERSEDED", message="A newer deployment replaced this plan.")
    db.flush()


def _queue(
    db: Session,
    deployment_id: uuid.UUID,
    target: Target,
    release: Release,
    user: User,
    request: Request | None,
) -> DeploymentRead:
    environment, version = target.environment, release.version
    variables = stack_variables(
        plan=version.plan,
        settings=target.settings,
        environment=environment,
        project=target.project,
        account=target.account,
        variables=target.variables,
        domain=domain_of(db, environment.id),
        platform_cidrs=platform_cidrs() if target.settings.access == "private" else [],
        image=release.image,
    )
    variables.update(release.restored or {})
    deployment = Deployment(
        id=deployment_id,
        project_id=target.project.id,
        repository_id=version.repository_id,
        commit_id=version.commit.id,
        architecture_version_id=version.id,
        aws_account_id=target.account.id,
        environment_id=environment.id,
        status="QUEUED" if release.image else "SOURCE_QUEUED",
        trigger_type="MANUAL",
        promoted_from_id=release.promoted_from,
        rolled_back_from_id=release.rolled_back_from,
        rollback_target_id=release.rollback_target,
        created_by=user.id,
        # wall clock: what is live and what comes before it follows from this order
        created_at=datetime.now(UTC),
        image_uri=release.image,
        config={
            "stack": WEB_APP,
            "variables": variables,
            "recipe": release.recipe,
            "release_command": release.release_command,
            "monthly_budget_usd": target.settings.monthly_budget_usd,
            "settings": target.settings.model_dump(),
            "variables_fingerprint": release.fingerprint
            or config_fingerprint(target.variables, environment.secret_version_id),
        },
    )
    db.add(deployment)
    try:
        db.flush()
    except IntegrityError:  # two requests at the same moment
        db.rollback()
        raise Conflict("Another deployment of this environment has just started.") from None
    built = release.image is not None
    for order, step in enumerate(STEPS, start=1):
        skipped = built and step in {"SOURCE", "BUILD"}
        db.add(
            DeploymentStep(
                deployment_id=deployment.id,
                step_type=step,
                step_order=order,
                status="SKIPPED" if skipped else "QUEUED",
                output_data={"image": release.image, "reused": True}
                if skipped and step == "BUILD"
                else None,
                input_data={"upload_url": release.upload_url}
                if step == "SOURCE" and release.upload_url
                else None,
            )
        )
    kind = (
        "ROLLBACK"
        if release.rollback_target
        else "PROMOTION"
        if release.promoted_from
        else "DEPLOYMENT"
    )
    source_id = release.rollback_target or release.promoted_from
    audit.record(
        db,
        team_id=target.project.team_id,
        action=f"{kind}_REQUESTED",
        target_type="deployment",
        target_id=deployment.id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={
            "environment": environment.name,
            "commit": version.commit.sha,
            "image": release.image,
            "access": target.settings.access,
            "aws_account": target.account.aws_account_id,
            "source_deployment_id": str(source_id) if source_id else None,
        },
    )
    db.commit()
    return read(db, deployment)


# ───────────────────────── actions ─────────────────────────
def create_deployment(
    db: Session,
    project_id: uuid.UUID,
    user: User,
    data: DeploymentCreateRequest,
    request: Request | None = None,
    *,
    promoted_from: uuid.UUID | None = None,
) -> DeploymentRead:
    """Queue the plan of a release. A person approves it before anything changes."""
    project = get_project_for_user(db, user, project_id, "ADMIN")
    environment, owner = environment_for(db, data.environment_id, user, "ADMIN")
    if owner.id != project.id:
        raise NotFound("Environment not found.")
    require_deploy()
    version = _version(db, data.architecture_version_id, project)
    target = _checked_target(
        db, environment, project, version, allow_missing=data.allow_missing_variables
    )
    limit_team(db, project.team_id, "deploy_plan")
    _make_room(db, environment)
    deployment_id = uuid.uuid4()
    if isinstance(data.source, ImageSource):
        release = _from_image(target, version, data.source.image_uri)
    else:
        release = _from_repository(target, version, deployment_id)
    release = replace(release, promoted_from=promoted_from)
    return _queue(db, deployment_id, target, release, user, request)


def promote_deployment(
    db: Session,
    deployment_id: uuid.UUID,
    user: User,
    data: PromoteDeploymentRequest,
    request: Request | None = None,
) -> DeploymentRead:
    """The same commit and design in another environment, with that environment's own settings.
    The same image is used; only a value that is compiled into it, such as a public API address,
    or another AWS account makes a new build necessary."""
    source, project = deployment_for(db, deployment_id, user, "ADMIN")
    if source.status != "SUCCESS":
        raise Conflict("Only a successful deployment can be promoted.")
    if source.environment_id == data.environment_id:
        raise BadRequest("Choose another environment to promote to.")
    built_here = (source.config or {}).get("recipe") is not None
    return create_deployment(
        db,
        project.id,
        user,
        DeploymentCreateRequest(
            environment_id=data.environment_id,
            architecture_version_id=source.architecture_version_id,
            source=RepositorySource()
            if built_here
            else ImageSource(type="image", image_uri=source.image_uri or ""),
            allow_missing_variables=data.allow_missing_variables,
        ),
        request,
        promoted_from=source.id,
    )


def _rollback_target(
    db: Session, environment: Environment, newest: Deployment, wanted: uuid.UUID | None
) -> Deployment:
    """A successful release of this environment since it was last destroyed."""
    destroyed_at = db.scalar(
        select(Deployment.created_at)
        .where(Deployment.environment_id == environment.id, Deployment.status == "DESTROYED")
        .order_by(Deployment.created_at.desc())
        .limit(1)
    )
    query = select(Deployment).where(
        Deployment.environment_id == environment.id,
        Deployment.status == "SUCCESS",
        Deployment.id != newest.id,
    )
    if destroyed_at is not None:
        query = query.where(Deployment.created_at > destroyed_at)
    if wanted is not None:
        query = query.where(Deployment.id == wanted)
    found = db.scalar(query.order_by(Deployment.created_at.desc()).limit(1))
    if found is None:
        raise Conflict("There is no earlier successful release of this environment to go back to.")
    return found


def rollback_environment(
    db: Session,
    environment_id: uuid.UUID,
    user: User,
    data: RollbackDeploymentRequest,
    request: Request | None = None,
) -> DeploymentRead:
    """Bring back an earlier release: its image, variables and secret version, on the size the
    environment has today. The database keeps its data and its schema."""
    environment, project = environment_for(db, environment_id, user, "ADMIN")
    require_deploy()
    newest = applied_deployment(db, environment.id)
    if newest is None:
        raise Conflict("Nothing is deployed in this environment.")
    earlier = _rollback_target(db, environment, newest, data.target_deployment_id)
    version = _version(db, earlier.architecture_version_id, project)
    target = _checked_target(db, environment, project, version, allow_missing=True)
    limit_team(db, project.team_id, "deploy_plan")
    _make_room(db, environment)
    before = earlier.config["variables"]
    restored = {name: before[name] for name in RELEASE_VARIABLES}
    current = newest.config["variables"].get("database")
    if current is not None:  # a database never goes back to an older engine version
        restored["database"] = {
            "engine": current["engine"],
            "engine_version": current["engine_version"],
            **target.settings.database.model_dump(),
        }
    release = Release(
        version=version,
        image=earlier.image_uri,
        recipe=earlier.config.get("recipe"),
        restored=restored,
        fingerprint=earlier.config.get("variables_fingerprint"),
        rolled_back_from=newest.id,
        rollback_target=earlier.id,
    )
    return _queue(db, uuid.uuid4(), target, release, user, request)
