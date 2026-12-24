"""Creating a deployment: a release, a promotion to another environment, or a rollback. All three
queue the same work and end at the same approval; nothing here changes AWS (ADR-029/036/041)."""

from __future__ import annotations

import uuid
from collections.abc import Collection
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError
from cloudpilot_ai.automation import WEB_APP
from cloudpilot_ai.contracts import AnalysisReport, ArchitecturePlan, ComponentType
from cloudpilot_ai.deployment.stack_inputs import image_owner, part, parts, start_order
from fastapi import Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import BadRequest, Conflict, NotFound, UpstreamError
from app.core.permissions import get_project_for_user
from app.core.ratelimit import limit_team
from app.core.switches import require_on
from app.deploy import aws, build, preflight, sharing
from app.deploy.jobs import SERVER_STEPS, STEPS, close
from app.deploy.network import platform_cidrs
from app.deploy.onboarding import OnboardingNames
from app.deploy.recipe import recipes_for, release_commands
from app.deploy.stack import plain_values, restored, stack_variables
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
    Server,
    User,
)
from app.modules.aws_accounts.access import customer_session, require_place
from app.modules.deployments.queries import deployment_for, read
from app.modules.deployments.schemas import (
    DeploymentCreateRequest,
    DeploymentRead,
    ImageSource,
    PromoteDeploymentRequest,
    RepositorySource,
    RollbackDeploymentRequest,
)
from app.modules.environments.lookup import (
    account_of,
    applied_deployment,
    base_of,
    domain_of,
    environment_for,
    in_progress,
    server_of,
    variables_in_use,
)
from app.modules.environments.settings import EnvironmentSettings, merged
from app.modules.environments.suggestions import REFERENCE
from app.modules.environments.variables import config_fingerprint, needed_variables
from app.servers import fleet
from app.servers.plan import RELEASE_VARIABLES as SERVER_RELEASE_VARIABLES
from app.servers.plan import image_names, server_variables

UPLOAD_SECONDS = 3600


@dataclass(frozen=True)
class Origin:
    """Who started a deployment. An automatic one has no user: a rule of the environment did."""

    user_id: uuid.UUID | None = None
    request: Request | None = None
    automatic: bool = False
    # why the environment's standing approval must not cover this one
    needs_person: str | None = None


@dataclass(frozen=True)
class Version:
    """A design, and the analyzed commit that is deployed with it."""

    id: uuid.UUID
    analysis_id: uuid.UUID
    repository_id: uuid.UUID
    commit: Commit
    plan: ArchitecturePlan
    report: AnalysisReport


@dataclass(frozen=True)
class Target:
    """Where a release goes."""

    environment: Environment
    project: Project
    settings: EnvironmentSettings
    variables: list[EnvironmentVariable]
    # one of the two
    account: AWSAccount | None
    server: Server | None
    secrets: Environment  # whose secret values it uses: itself, or what it is a copy of


@dataclass(frozen=True)
class Release:
    """What is deployed. ``images`` and ``site`` hold what exists already; the build makes the
    rest from ``recipes``."""

    version: Version
    images: dict[str, str] = field(default_factory=dict)  # service of the repository -> image
    site: dict[str, Any] | None = None
    recipes: list[dict[str, Any]] = field(default_factory=list)
    upload_url: str | None = None  # set when something has to be built in AWS
    needs_source: bool = False
    # input of an earlier release to go back to, and the fingerprint of its source
    earlier: dict[str, Any] | None = None
    source: dict[str, Any] | None = None
    fingerprint: str | None = None
    promoted_from: uuid.UUID | None = None
    rolled_back_from: uuid.UUID | None = None
    rollback_target: uuid.UUID | None = None


# ───────────────────────── input ─────────────────────────
def version_of(
    db: Session,
    version_id: uuid.UUID,
    project: Project,
    analysis_id: uuid.UUID | None = None,
) -> Version:
    """The design with the commit it was made from, or with a newer one that fits it."""
    row = db.get(ArchitectureVersion, version_id)
    analysis = db.get(RepositoryAnalysis, analysis_id or row.source_analysis_id) if row else None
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
        analysis_id=analysis.id,
        repository_id=repository.id,
        commit=commit,
        plan=ArchitecturePlan.model_validate(row.architecture_data or {}, strict=False),
        report=AnalysisReport.model_validate(analysis.analysis_data or {}, strict=False),
    )


def _checked_target(
    db: Session,
    environment: Environment,
    project: Project,
    version: Version,
    *,
    allow_missing: bool,
    known_missing: Collection[str] = (),
) -> Target:
    """The environment with everything it needs, or one answer listing all that is missing."""
    account, server = account_of(db, environment), server_of(db, environment)
    settings = merged(environment.size, environment.settings, {})  # type: ignore[arg-type]
    variables = variables_in_use(db, environment)
    needed = needed_variables(version.report.model_dump(mode="json"))
    has_servers = part(version.plan, ComponentType.ECS_SERVICE) is not None
    present = {v.name for v in variables} | set(known_missing)
    missing = sorted(needed - present) if has_servers else []
    findings = [
        *preflight.check_architecture(version.plan),
        *preflight.check_fit(version.plan, version.report),
        *(preflight.check_server(server) if server else preflight.check_account(account)),
        *preflight.check_many(version.plan, variables, account, on_server=server is not None),
        *preflight.check_alarms(settings, account),
        *preflight.check_environment(settings, [] if allow_missing else missing),
        *preflight.check_references(
            plain_values(variables), version.plan, on_server=server is not None
        ),
    ]
    if findings:
        raise BadRequest(
            " ".join(f.message for f in findings),
            details=[{"code": f.code, "message": f.message} for f in findings],
        )
    secrets = base_of(db, environment)
    return Target(environment, project, settings, variables, account, server, secrets)


# ───────────────────────── images and files ─────────────────────────
def _from_repository(target: Target, version: Version, deployment_id: uuid.UUID) -> Release:
    """Reuse what the same recipes made before, or prepare the build of the rest."""
    project_id = str(target.project.id)
    recipes = recipes_for(
        version.report,
        version.plan,
        commit_sha=version.commit.sha,
        # what a name in a value stands for is known when it runs, not while it is built
        variables={
            name: value
            for name, value in plain_values(target.variables).items()
            if not REFERENCE.search(value)
        },
    )
    if target.server is not None:  # built there; what the server has already it uses again
        images = image_names(target.environment, recipes)
        return Release(version=version, images=images, recipes=recipes, needs_source=True)
    account = target.account
    assert account is not None  # noqa: S101 - checked with the target
    repository, prefix = build.repository_name(project_id), build.site_prefix(project_id)
    sites = OnboardingNames(account.aws_account_id, account.id.hex[:8]).sites_bucket
    session = customer_session(
        account,
        purpose="source",
        actions=["ecr:DescribeImages", "s3:GetObject", "s3:PutObject"],
        resources=[
            f"arn:aws:ecr:{account.default_region}:{account.aws_account_id}:repository/{repository}",
            f"arn:aws:s3:::{sites}/manifests/{prefix}/*",
            f"arn:aws:s3:::{account.state_bucket}/{build.source_key(str(deployment_id))}",
        ],
        duration_s=UPLOAD_SECONDS,
    )
    registry = f"{account.aws_account_id}.dkr.ecr.{account.default_region}.amazonaws.com"
    images, site = {}, None
    try:
        for recipe in recipes:
            if recipe["output"] == "site":
                site = build.site_release(session, sites, prefix, recipe["tag"])
            elif digest := build.image_digest(session, repository, recipe["tag"]):
                images[recipe["service"]] = f"{registry}/{repository}@{digest}"
    except (ClientError, BotoCoreError) as exc:
        raise UpstreamError("AWS did not answer about earlier builds.") from exc
    release = Release(version=version, images=images, site=site, recipes=recipes)
    if len(images) + (site is not None) == len(recipes):
        return release
    key = build.source_key(str(deployment_id))
    url = aws.upload_url(session, account.state_bucket or "", key, UPLOAD_SECONDS)
    return replace(release, upload_url=url, needs_source=True)


def _from_image(target: Target, version: Version, image: str) -> Release:
    account = target.account
    if account is None:
        raise BadRequest("On a server, CloudPilot builds the repository; it takes no image yet.")
    registry = f"{account.aws_account_id}.dkr.ecr.{account.default_region}.amazonaws.com/"
    if not image.startswith(registry):
        raise BadRequest(f"The image must be in this environment's own registry ({registry}…).")
    owners = {image_owner(c) for c in parts(version.plan, ComponentType.ECS_SERVICE)}
    if len(owners) != 1 or part(version.plan, ComponentType.S3):
        raise BadRequest(
            "One image cannot replace everything this design runs. Deploy the repository instead."
        )
    return Release(version=version, images={owners.pop(): image})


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


def _variables(
    db: Session, target: Target, release: Release, newest: Deployment | None
) -> dict[str, Any]:
    """Input of the stack, or of the plan for a server."""
    environment, plan = target.environment, release.version.plan
    cidrs = platform_cidrs() if target.settings.access == "private" else []
    domain = domain_of(db, environment.id)
    if target.server is not None:
        today = server_variables(
            plan=plan,
            settings=target.settings,
            environment=environment,
            server=target.server,
            variables=target.variables,
            domain=domain,
            platform_cidrs=cidrs,
            images=release.images,
            others=fleet.others_of(db, environment.id),
        )
        if release.earlier is None:
            return today
        return restored(today, release.earlier, SERVER_RELEASE_VARIABLES)
    assert target.account is not None  # noqa: S101 - checked with the target
    today = stack_variables(
        plan=plan,
        settings=target.settings,
        environment=environment,
        secrets=target.secrets,
        project=target.project,
        account=target.account,
        variables=target.variables,
        domain=domain,
        platform_cidrs=cidrs,
        images=release.images,
        site=release.site,
    )
    if release.earlier is None:
        return today | _place(db, target, today["services"])
    variables = restored(today, release.earlier)
    variables |= _place(db, target, variables["services"])
    live = newest.config["variables"].get("database") if newest else None
    if live is not None:  # a database never goes back to an older engine version
        engine = {name: live[name] for name in ("engine", "engine_version")}
        variables["database"] = {**target.settings.database.model_dump(), **engine}
    return variables


def _place(db: Session, target: Target, services: dict[str, Any]) -> dict[str, Any]:
    """Its own network, or a place in somebody else's: the doors are taken with this plan."""
    assert target.account is not None  # noqa: S101 - checked with the target
    place = sharing.find(
        db, target.environment, target.project, target.account, target.settings, services
    )
    sharing.take(db, target.environment, place)
    return place.variables()


def _queue(
    db: Session,
    deployment_id: uuid.UUID,
    target: Target,
    release: Release,
    origin: Origin,
    *,
    newest: Deployment | None = None,
) -> Deployment:
    environment, version = target.environment, release.version
    variables = _variables(db, target, release, newest)
    steps: tuple[str, ...] = SERVER_STEPS if target.server else STEPS
    if target.server and not variables["server"]["fleet"]:
        steps = tuple(step for step in steps if step != "SERVERS")
    deployment = Deployment(
        id=deployment_id,
        project_id=target.project.id,
        repository_id=version.repository_id,
        commit_id=version.commit.id,
        architecture_version_id=version.id,
        analysis_id=version.analysis_id,
        aws_account_id=target.account.id if target.account else None,
        server_id=target.server.id if target.server else None,
        environment_id=environment.id,
        status="SOURCE_QUEUED" if release.needs_source else "QUEUED",
        trigger_type="AUTO" if origin.automatic else "MANUAL",
        promoted_from_id=release.promoted_from,
        rolled_back_from_id=release.rolled_back_from,
        rollback_target_id=release.rollback_target,
        created_by=origin.user_id,
        created_with=audit.request_info(origin.request).token,
        # wall clock: what is live and what comes before it follows from this order
        created_at=datetime.now(UTC),
        image_uri=next((s["image"] for s in variables["services"].values()), None),
        config={
            "stack": WEB_APP,
            "commit_sha": version.commit.sha,
            "variables": variables,
            "recipes": release.recipes,
            "image_owners": {
                c.id: image_owner(c) for c in parts(version.plan, ComponentType.ECS_SERVICE)
            },
            "has_site": part(version.plan, ComponentType.S3) is not None,
            "start_order": start_order(version.plan),
            "jobs_once": [
                c.id
                for c in parts(version.plan, ComponentType.ECS_SERVICE)
                if c.config.get("role") == "job" and c.config.get("once")
            ],
            # an earlier release already changed the database; going back never changes it again
            "release_commands": []
            if release.earlier is not None
            else release_commands(version.plan),
            "monthly_budget_usd": target.settings.monthly_budget_usd,
            "settings": target.settings.model_dump(),
            "needs_person": origin.needs_person,
            "variables_fingerprint": release.fingerprint
            or config_fingerprint(target.variables, target.secrets.secret_version_id),
        },
    )
    if release.source is not None:
        deployment.config = {**deployment.config, "source": release.source}
    db.add(deployment)
    try:
        db.flush()
    except IntegrityError:  # two requests at the same moment
        db.rollback()
        raise Conflict("Another deployment of this environment has just started.") from None
    # a server decides itself what it has to build
    before_plan = {"SOURCE"} if target.server else {"SOURCE", "BUILD"}
    for order, step in enumerate(steps, start=1):
        skipped = not release.needs_source and step in before_plan
        db.add(
            DeploymentStep(
                deployment_id=deployment.id,
                step_type=step,
                step_order=order,
                status="SKIPPED" if skipped else "QUEUED",
                output_data={"built": [], "reused": sorted(r["service"] for r in release.recipes)}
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
        actor_user_id=origin.user_id,
        request=audit.request_info(origin.request),
        details={
            "environment": environment.name,
            "automatic": origin.automatic,
            "commit": version.commit.sha,
            "images": sorted({s["image"] for s in variables["services"].values() if s["image"]}),
            "access": target.settings.access,
            "aws_account": target.account.aws_account_id if target.account else None,
            "server": target.server.name if target.server else None,
            "source_deployment_id": str(source_id) if source_id else None,
        },
    )
    db.commit()
    return deployment


def _limit(db: Session, project: Project, origin: Origin) -> None:
    require_on(db, "deployments", project.team_id)
    limit_team(db, project.team_id, "deploy_auto" if origin.automatic else "deploy_plan")


def release_version(
    db: Session,
    environment: Environment,
    project: Project,
    version: Version,
    origin: Origin,
    *,
    allow_missing: bool = False,
    known_missing: Collection[str] = (),
    image: str | None = None,
    promoted_from: uuid.UUID | None = None,
) -> Deployment:
    """Queue the plan of a release. ``known_missing`` are variables a person already went on
    without. The caller checked the right to do this."""
    require_place(environment)
    target = _checked_target(
        db,
        environment,
        project,
        version,
        allow_missing=allow_missing,
        known_missing=known_missing,
    )
    _limit(db, project, origin)
    _make_room(db, environment)
    deployment_id = uuid.uuid4()
    release = (
        _from_image(target, version, image)
        if image
        else _from_repository(target, version, deployment_id)
    )
    return _queue(db, deployment_id, target, replace(release, promoted_from=promoted_from), origin)


def go_back(
    db: Session,
    environment: Environment,
    project: Project,
    origin: Origin,
    wanted: uuid.UUID | None = None,
) -> Deployment:
    """Queue an earlier release: its image, variables and secret version, on the size the
    environment has today. The caller checked the right to do this."""
    require_place(environment)
    newest = applied_deployment(db, environment.id)
    if newest is None:
        raise Conflict("Nothing is deployed in this environment.")
    earlier = _rollback_target(db, environment, newest, wanted)
    version = version_of(db, earlier.architecture_version_id, project, earlier.analysis_id)
    target = _checked_target(db, environment, project, version, allow_missing=True)
    _limit(db, project, origin)
    _make_room(db, environment)
    before = dict(earlier.config["variables"])
    if "services" not in before:
        raise Conflict("That release was made by an older version of CloudPilot; deploy it again.")
    if earlier.server_id != environment.server_id:
        raise Conflict("That release ran in another place; deploy its commit here instead.")
    release = Release(
        version=version,
        recipes=earlier.config.get("recipes") or [],
        earlier=before,
        source=earlier.config.get("source") if target.server else None,
        fingerprint=earlier.config.get("variables_fingerprint"),
        rolled_back_from=newest.id,
        rollback_target=earlier.id,
    )
    return _queue(db, uuid.uuid4(), target, release, origin, newest=newest)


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
    project = get_project_for_user(db, user, project_id)
    environment, owner = environment_for(db, data.environment_id, user, "deploy")
    if owner.id != project.id:
        raise NotFound("Environment not found.")
    deployment = release_version(
        db,
        environment,
        project,
        version_of(db, data.architecture_version_id, project, data.analysis_id),
        Origin(user.id, request),
        allow_missing=data.allow_missing_variables,
        image=data.source.image_uri if isinstance(data.source, ImageSource) else None,
        promoted_from=promoted_from,
    )
    return read(db, deployment, user)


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
    source, project = deployment_for(db, deployment_id, user)
    environment_for(db, data.environment_id, user, "deploy")
    if source.status != "SUCCESS":
        raise Conflict("Only a successful deployment can be promoted.")
    if source.environment_id == data.environment_id:
        raise BadRequest("Choose another environment to promote to.")
    built_here = bool((source.config or {}).get("recipes"))
    return create_deployment(
        db,
        project.id,
        user,
        DeploymentCreateRequest(
            environment_id=data.environment_id,
            architecture_version_id=source.architecture_version_id,
            analysis_id=source.analysis_id,
            source=RepositorySource()
            if built_here
            else ImageSource(type="image", image_uri=source.image_uri or ""),
            allow_missing_variables=data.allow_missing_variables,
        ),
        request,
        promoted_from=source.id,
    )


def last_attempt(db: Session, environment_id: uuid.UUID) -> Deployment | None:
    """The newest release that ran its course, well or not."""
    last = db.scalar(
        select(Deployment)
        .where(
            Deployment.environment_id == environment_id,
            Deployment.status.in_(["SUCCESS", "FAILED", "TIMED_OUT", "BLOCKED", "DESTROYED"]),
        )
        .order_by(Deployment.created_at.desc(), Deployment.id.desc())
        .limit(1)
    )
    return last if last is not None and last.status != "DESTROYED" else None


def deploy_again(
    db: Session, environment_id: uuid.UUID, user: User, request: Request | None = None
) -> DeploymentRead:
    """The same commit and design as the last time, with the settings and variables of now."""
    environment, project = environment_for(db, environment_id, user, "deploy")
    last = last_attempt(db, environment.id)
    if last is None:
        raise Conflict("Nothing was deployed in this environment yet.")
    version = version_of(db, last.architecture_version_id, project, last.analysis_id)
    deployment = release_version(
        db,
        environment,
        project,
        version,
        Origin(user.id, request),
        # what the last one did without, this one may as well
        known_missing=needed_variables(version.report.model_dump(mode="json")),
        image=None if (last.config or {}).get("recipes") else last.image_uri,
    )
    return read(db, deployment, user)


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
    """Bring back an earlier release. The database keeps its data and its schema."""
    environment, project = environment_for(db, environment_id, user, "deploy")
    origin = Origin(user.id, request)
    return read(db, go_back(db, environment, project, origin, data.target_deployment_id), user)
