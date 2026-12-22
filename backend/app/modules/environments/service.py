"""Environments, their variables and their domain. Secret values and certificates live in the
customer's AWS account: the API writes them there directly, with a session that can do nothing
else, and keeps only names, versions and references (ADR-036..039)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError
from cloudpilot_ai.architecture.presets import Shape, total
from cloudpilot_ai.architecture.pricing import PriceTable, PriceTableMissing, load_prices
from cloudpilot_ai.architecture.web_app import CACHE_ENV, DATABASE_ENV, eligibility
from cloudpilot_ai.automation import MANAGED_CACHES, MANAGED_DATABASES
from cloudpilot_ai.contracts import AnalysisReport
from fastapi import Request
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import BadRequest, Conflict, NotFound, UpstreamError
from app.core.permissions import Permission, access_to, get_project_for_user, require
from app.core.ratelimit import limit_team
from app.deploy import domains, secrets_store
from app.models import (
    AWSAccount,
    Deployment,
    DeploymentStep,
    Environment,
    EnvironmentDomain,
    EnvironmentVariable,
    Project,
    Repository,
    RepositoryAnalysis,
    User,
)
from app.models.deployment import IN_PROGRESS
from app.modules.aws_accounts.access import customer_session
from app.modules.environments.schemas import (
    DnsRecord,
    DomainRead,
    DomainRequest,
    EnvironmentCreateRequest,
    EnvironmentRead,
    EnvironmentUpdateRequest,
    EstimateLine,
    EstimateRead,
    ServiceEstimate,
    SizeRead,
    VariableRead,
    VariablesRead,
    VariablesUpdateRequest,
)
from app.modules.environments.settings import (
    EnvironmentSettings,
    Size,
    changed_keys,
    defaults,
    merged,
    monthly_lines,
)

# Provided by the deployment when it creates a database.
DATABASE_VARIABLES = frozenset(DATABASE_ENV)


# ───────────────────────── access ─────────────────────────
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


def _account(db: Session, account_id: uuid.UUID | None, project: Project) -> AWSAccount | None:
    if account_id is None:
        return None
    account = db.get(AWSAccount, account_id)
    if account is None or account.team_id != project.team_id:
        raise NotFound("AWS account not found.")
    return account


def account_of(db: Session, environment: Environment) -> AWSAccount | None:
    return db.get(AWSAccount, environment.aws_account_id) if environment.aws_account_id else None


def _record(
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


# ───────────────────────── environments ─────────────────────────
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


def _read(db: Session, environment: Environment, project: Project, user: User) -> EnvironmentRead:
    live = live_deployment(db, environment.id)
    settings = merged(environment.size, environment.settings, {})  # type: ignore[arg-type]
    deployed = (live.config or {}).get("settings") if live else None
    latest = db.scalar(
        select(Deployment)
        .where(Deployment.environment_id == environment.id)
        .order_by(Deployment.created_at.desc(), Deployment.id.desc())
        .limit(1)
    )
    return EnvironmentRead(
        id=environment.id,
        project_id=environment.project_id,
        aws_account_id=environment.aws_account_id,
        name=environment.name,
        size=environment.size,
        settings=settings,
        pending_settings=changed_keys(deployed, settings.model_dump()) if deployed else [],
        has_infrastructure=applied_deployment(db, environment.id) is not None,
        protected=environment.protected,
        restricted=environment.restricted,
        four_eyes=environment.four_eyes,
        permissions=sorted(
            access_to(
                db, user, project.team_id, project_id=project.id, environment=environment
            ).permissions
        ),
        created_at=environment.created_at,
        updated_at=environment.updated_at,
        url=(live.outputs or {}).get("url") if live else None,
        live_deployment_id=live.id if live else None,
        latest_deployment_id=latest.id if latest else None,
        latest_deployment_status=latest.status if latest else None,
    )


def _shape(db: Session, project_id: uuid.UUID) -> Shape:
    """What CloudPilot would run for this project's code."""
    report = _newest_report(db, project_id)
    if not report:
        return Shape()
    fit = eligibility(AnalysisReport.model_validate(report, strict=False))
    return fit.shape if fit.containers or fit.site else Shape(engine=fit.engine)


def _prices(region: str) -> PriceTable:
    try:
        return load_prices(region)
    except PriceTableMissing:
        raise BadRequest(f"CloudPilot has no prices for {region} yet.") from None


def list_sizes(db: Session, project_id: uuid.UUID, user: User, region: str) -> list[SizeRead]:
    """The sizes to start from, with what each costs for this project in a region."""
    get_project_for_user(db, user, project_id)
    shape, prices = _shape(db, project_id), _prices(region)
    sizes: tuple[Size, ...] = ("development", "staging", "production")
    return [
        SizeRead(
            size=size,
            settings=defaults(size),
            monthly_usd=total(monthly_lines(defaults(size), shape, prices)),
        )
        for size in sizes
    ]


def estimate_settings(
    db: Session, environment_id: uuid.UUID, user: User, change: dict[str, Any]
) -> EstimateRead:
    """What a change of the settings would cost, before it is saved."""
    environment, _ = environment_for(db, environment_id, user)
    account = account_of(db, environment)
    prices = _prices(account.default_region if account else "us-east-1")
    shape = _shape(db, environment.project_id)
    settings = EnvironmentSettings.model_validate(
        _validated(environment.size, environment.settings, change)
    )
    lines = monthly_lines(settings, shape, prices)
    return EstimateRead(
        region=prices.region,
        database=shape.engine,
        cache=shape.cache,
        site=shape.site,
        services=[
            ServiceEstimate(
                name=name,
                worker=name in shape.single,
                size=settings.size_of(name, worker=name in shape.single),
            )
            for name in shape.containers
        ],
        monthly_usd=total(lines),
        lines=[
            EstimateLine(part=line.part, monthly_usd=line.monthly_usd, basis=line.basis)
            for line in lines
        ],
        pricing_as_of=prices.pricing_as_of,
    )


def list_environments(db: Session, project_id: uuid.UUID, user: User) -> list[EnvironmentRead]:
    project = get_project_for_user(db, user, project_id)
    rows = db.scalars(
        select(Environment)
        .where(Environment.project_id == project_id, Environment.archived_at.is_(None))
        .order_by(Environment.created_at, Environment.id)
        .limit(100)
    ).all()
    return [_read(db, row, project, user) for row in rows]


def get_environment(db: Session, environment_id: uuid.UUID, user: User) -> EnvironmentRead:
    environment, project = environment_for(db, environment_id, user)
    return _read(db, environment, project, user)


def _validated(size: str, stored: dict[str, Any], change: dict[str, Any]) -> dict[str, Any]:
    try:
        return merged(size, stored, change).model_dump()  # type: ignore[arg-type]
    except ValidationError as exc:
        raise BadRequest(
            "Some settings are not valid.",
            details=[
                {"setting": ".".join(map(str, e["loc"])), "message": e["msg"]} for e in exc.errors()
            ],
        ) from None


def create_environment(
    db: Session,
    project_id: uuid.UUID,
    user: User,
    data: EnvironmentCreateRequest,
    request: Request | None = None,
) -> EnvironmentRead:
    project = get_project_for_user(db, user, project_id, "environments")
    account = _account(db, data.aws_account_id, project)
    environment = Environment(
        id=uuid.uuid4(),
        project_id=project.id,
        aws_account_id=account.id if account else None,
        name=data.name,
        size=data.size,
        settings=_validated(data.size, {}, data.settings),
        protected=data.size == "production",
        created_by=user.id,
    )
    db.add(environment)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise Conflict(f"This project already has an environment named {data.name}.") from None
    _record(db, project, environment, user, request, "ENVIRONMENT_CREATED", {"size": data.size})
    db.commit()
    db.refresh(environment)
    return _read(db, environment, project, user)


def update_environment(
    db: Session,
    environment_id: uuid.UUID,
    user: User,
    data: EnvironmentUpdateRequest,
    request: Request | None = None,
) -> EnvironmentRead:
    # an admin who could lift these alone would be the one person they protect against
    lifted = data.protected is False or data.four_eyes is False
    needed: Permission = "own" if lifted else "environments"
    environment, project = environment_for(db, environment_id, user, needed)
    changes: list[str] = []
    if data.aws_account_id is not None and data.aws_account_id != environment.aws_account_id:
        account = _account(db, data.aws_account_id, project)
        if environment.secret_arn or applied_deployment(db, environment.id):
            raise Conflict(
                "This environment already has resources in its AWS account. Destroy it first, or "
                "create another environment for the other account."
            )
        if in_progress(db, environment.id) or domain_of(db, environment.id):
            raise Conflict("Finish the running deployment and remove the domain first.")
        environment.aws_account_id = account.id if account else None
        changes.append("aws_account_id")
    if data.settings is not None:
        before = merged(environment.size, environment.settings, {}).model_dump()  # type: ignore[arg-type]
        after = _validated(environment.size, environment.settings, data.settings)
        changes += changed_keys(before, after)
        environment.settings = after
    for switch in ("protected", "restricted", "four_eyes"):
        wanted = getattr(data, switch)
        if wanted is not None and wanted != getattr(environment, switch):
            setattr(environment, switch, wanted)
            changes.append(switch)
    if changes:
        _record(
            db, project, environment, user, request, "ENVIRONMENT_UPDATED", {"changed": changes}
        )
    db.commit()
    db.refresh(environment)
    return _read(db, environment, project, user)


def archive_environment(
    db: Session, environment_id: uuid.UUID, user: User, request: Request | None = None
) -> None:
    """Hide an environment whose infrastructure is gone. History stays."""
    environment, project = environment_for(db, environment_id, user, "environments")
    if applied_deployment(db, environment.id) or in_progress(db, environment.id):
        raise Conflict("Destroy the environment's infrastructure before removing it.")
    if domain_of(db, environment.id) is not None:
        raise Conflict("Remove the environment's domain first.")
    if environment.secret_arn:
        _delete_secrets(db, environment)
    environment.archived_at = datetime.now(UTC)
    environment.name = f"{environment.name[:11]}-{environment.id.hex[:8]}"  # frees the name
    _record(db, project, environment, user, request, "ENVIRONMENT_ARCHIVED", {})
    db.commit()


def environment_tags(environment: Environment) -> dict[str, str]:
    return {
        "cloudpilot:environment-id": str(environment.id),
        "cloudpilot:project-id": str(environment.project_id),
        "cloudpilot:managed-by": "cloudpilot",
    }


# ───────────────────────── variables ─────────────────────────
def variables_of(db: Session, environment_id: uuid.UUID) -> list[EnvironmentVariable]:
    return list(
        db.scalars(
            select(EnvironmentVariable)
            .where(EnvironmentVariable.environment_id == environment_id)
            .order_by(EnvironmentVariable.name)
        )
    )


def needed_variables(report: dict[str, Any]) -> set[str]:
    """Names the analyzed code needs and the deployment does not provide by itself."""
    wanted = {v["name"] for v in report.get("env_vars", []) if v.get("required")} - {
        "PORT",
        "APP_URL",
    }
    engines = {d.get("engine") for d in report.get("data_stores", [])}
    if engines & MANAGED_DATABASES.keys():
        wanted -= DATABASE_VARIABLES
    return wanted - set(CACHE_ENV) if engines & MANAGED_CACHES else wanted


def _newest_report(db: Session, project_id: uuid.UUID) -> dict[str, Any]:
    report = db.scalar(
        select(RepositoryAnalysis.analysis_data)
        .join(Repository, Repository.id == RepositoryAnalysis.repository_id)
        .where(Repository.project_id == project_id, RepositoryAnalysis.analysis_data.is_not(None))
        .order_by(RepositoryAnalysis.created_at.desc())
        .limit(1)
    )
    return report or {}


def config_fingerprint(variables: list[EnvironmentVariable], version_id: str | None) -> str:
    """Identifies the values of a release without holding any secret."""
    plain = ";".join(f"{v.name}={v.plain_value}" for v in variables if v.kind == "plain")
    secret = ",".join(v.name for v in variables if v.kind == "secret")
    return uuid.uuid5(uuid.NAMESPACE_URL, f"{plain}|{secret}|{version_id}").hex


def read_variables(db: Session, environment_id: uuid.UUID, user: User) -> VariablesRead:
    environment, _ = environment_for(db, environment_id, user, "details")
    rows = variables_of(db, environment.id)
    live = live_deployment(db, environment.id)
    running = (live.config or {}).get("variables_fingerprint") if live else None
    return VariablesRead(
        variables=[VariableRead.model_validate(row) for row in rows],
        missing=sorted(
            needed_variables(_newest_report(db, environment.project_id))
            - {row.name for row in rows}
        ),
        pending=running is not None
        and running != config_fingerprint(rows, environment.secret_version_id),
    )


def update_variables(
    db: Session,
    environment_id: uuid.UUID,
    user: User,
    data: VariablesUpdateRequest,
    request: Request | None = None,
) -> VariablesRead:
    environment, project = environment_for(db, environment_id, user, "variables")
    limit_team(db, project.team_id, "variables")
    rows = {row.name: row for row in variables_of(db, environment.id)}
    removed = [name for name in dict.fromkeys(data.remove) if name in rows]

    changes: dict[str, str | None] = {name: None for name in removed if rows[name].kind == "secret"}
    for item in data.set:
        if item.kind == "secret":
            changes[item.name] = item.value.get_secret_value()
        elif item.name in rows and rows[item.name].kind == "secret":
            changes[item.name] = None  # the secret becomes a plain variable
    if changes:
        _write_secrets(db, environment, changes)

    for name in removed:
        db.delete(rows.pop(name))
    for item in data.set:
        row = rows.get(item.name)
        if row is None:
            row = EnvironmentVariable(environment_id=environment.id, name=item.name)
            db.add(row)
        # both columns before the flush: the table refuses a secret with a value
        row.plain_value = item.value.get_secret_value() if item.kind == "plain" else None
        row.kind = item.kind
        row.updated_by = user.id
        row.updated_at = datetime.now(UTC)
    _record(
        db,
        project,
        environment,
        user,
        request,
        "VARIABLES_CHANGED",
        {"set": sorted(i.name for i in data.set), "removed": sorted(removed)},
    )
    db.commit()
    return read_variables(db, environment.id, user)


def _secrets_session(db: Session, environment: Environment, *actions: str) -> Any:
    account = account_of(db, environment)
    name = secrets_store.secret_name(str(environment.id))
    scope = (
        f"arn:aws:secretsmanager:{account.default_region}:{account.aws_account_id}:secret:{name}-*"
        if account
        else ""
    )
    return customer_session(
        account,
        purpose="secrets",
        actions=[f"secretsmanager:{action}" for action in actions],
        resources=[scope],
    )


def _delete_secrets(db: Session, environment: Environment) -> None:
    """For an environment that never reached AWS; destroying one deletes them as well."""
    session = _secrets_session(db, environment, "DeleteSecret")
    try:
        secrets_store.delete(session, str(environment.id))
    except (ClientError, BotoCoreError) as exc:
        raise UpstreamError("AWS did not delete the environment's secrets.") from exc
    for row in variables_of(db, environment.id):
        if row.kind == "secret":
            db.delete(row)
    environment.secret_arn = environment.secret_version_id = None


def _write_secrets(db: Session, environment: Environment, changes: dict[str, str | None]) -> None:
    session = _secrets_session(
        db, environment, "CreateSecret", "GetSecretValue", "PutSecretValue", "TagResource"
    )
    try:
        saved = secrets_store.write(
            session,
            environment_id=str(environment.id),
            changes=changes,
            tags=environment_tags(environment),
        )
    except secrets_store.SecretTooLarge as exc:
        raise BadRequest(str(exc)) from None
    except (ClientError, BotoCoreError) as exc:
        code = exc.response["Error"]["Code"] if isinstance(exc, ClientError) else "network error"
        # never chain or log the original: its request parameters hold the values
        raise UpstreamError(f"AWS Secrets Manager did not accept the change ({code}).") from None
    environment.secret_arn = saved.arn
    environment.secret_version_id = saved.version_id


# ───────────────────────── domain ─────────────────────────
def domain_of(db: Session, environment_id: uuid.UUID) -> EnvironmentDomain | None:
    return db.scalar(
        select(EnvironmentDomain).where(EnvironmentDomain.environment_id == environment_id)
    )


def _domain_read(db: Session, row: EnvironmentDomain) -> DomainRead:
    records = [
        DnsRecord(purpose="certificate", name=r["name"], value=r["value"])
        for r in row.validation_records
    ]
    live = live_deployment(db, row.environment_id)
    target = (live.outputs or {}).get("cloudfront_domain") if live else None
    if target:
        records.append(DnsRecord(purpose="traffic", name=row.name, value=target))
    return DomainRead(name=row.name, status=row.status, records=records)


def _certificate_session(db: Session, environment: Environment) -> Any:
    return customer_session(
        account_of(db, environment),
        purpose="domain",
        actions=[
            "acm:RequestCertificate",
            "acm:DescribeCertificate",
            "acm:DeleteCertificate",
            "acm:AddTagsToCertificate",
        ],
        resources=["*"],
    )


def set_domain(
    db: Session,
    environment_id: uuid.UUID,
    user: User,
    data: DomainRequest,
    request: Request | None = None,
) -> DomainRead:
    environment, project = environment_for(db, environment_id, user, "environments")
    if domain_of(db, environment.id) is not None:
        raise Conflict("Remove the current domain first.")
    limit_team(db, project.team_id, "domain")
    session = _certificate_session(db, environment)
    try:
        certificate = domains.request(
            session, data.name, token=environment.id.hex, tags=environment_tags(environment)
        )
    except (ClientError, BotoCoreError) as exc:
        raise UpstreamError("AWS did not accept the certificate request.") from exc
    row = EnvironmentDomain(
        environment_id=environment.id,
        name=data.name,
        certificate_arn=certificate.arn,
        status=certificate.status,
        validation_records=certificate.records,
    )
    db.add(row)
    _record(db, project, environment, user, request, "DOMAIN_ADDED", {"domain": data.name})
    db.commit()
    return _domain_read(db, row)


def read_domain(db: Session, environment_id: uuid.UUID, user: User) -> DomainRead | None:
    """Current state; asks AWS while the certificate is waiting for the DNS record."""
    environment, _ = environment_for(db, environment_id, user)
    row = domain_of(db, environment.id)
    if row is None:
        return None
    if row.status != "ISSUED" or not row.validation_records:
        try:
            current = domains.describe(_certificate_session(db, environment), row.certificate_arn)
        except (ClientError, BotoCoreError) as exc:
            raise UpstreamError("AWS did not answer about the certificate.") from exc
        row.status, row.validation_records = current.status, current.records
        db.commit()
    return _domain_read(db, row)


def remove_domain(
    db: Session, environment_id: uuid.UUID, user: User, request: Request | None = None
) -> None:
    environment, project = environment_for(db, environment_id, user, "environments")
    row = domain_of(db, environment.id)
    if row is None:
        raise NotFound("This environment has no domain.")
    try:
        domains.delete(_certificate_session(db, environment), row.certificate_arn)
    except ClientError as exc:
        # still attached until the next deployment; an unused certificate costs nothing
        if exc.response["Error"]["Code"] != "ResourceInUseException":
            raise UpstreamError("AWS did not delete the certificate.") from exc
    db.delete(row)
    _record(db, project, environment, user, request, "DOMAIN_REMOVED", {"domain": row.name})
    db.commit()


def in_progress(db: Session, environment_id: uuid.UUID) -> Deployment | None:
    return db.scalar(
        select(Deployment).where(
            Deployment.environment_id == environment_id, Deployment.status.in_(IN_PROGRESS)
        )
    )
