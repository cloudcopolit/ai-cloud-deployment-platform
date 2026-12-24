"""Variables of an environment. The values of secrets leave this process at once: to AWS Secrets
Manager in the customer's account, or sealed so that only the customer's server can read them.
CloudPilot keeps names and references (ADR-037, ADR-056)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError
from cloudpilot_ai.architecture.web_app import CACHE_ENV, DATABASE_ENV
from cloudpilot_ai.automation import MANAGED_CACHES, MANAGED_DATABASES
from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BadRequest, Conflict, UpstreamError
from app.core.ratelimit import limit_team
from app.deploy import secrets_store
from app.models import (
    Environment,
    EnvironmentVariable,
    Repository,
    RepositoryAnalysis,
    Server,
    User,
)
from app.modules.aws_accounts.access import customer_session
from app.modules.environments.lookup import (
    account_of,
    base_of,
    environment_for,
    environment_tags,
    live_deployment,
    not_a_copy,
    record,
    server_of,
    variables_in_use,
    variables_of,
)
from app.modules.environments.schemas import (
    VariableRead,
    VariablesRead,
    VariablesUpdateRequest,
)
from app.modules.environments.suggestions import make_up, suggest
from app.servers import sealing

# Provided by the deployment when it creates a database.
DATABASE_VARIABLES = frozenset(DATABASE_ENV)


def needed_variables(report: dict[str, Any], *, required: bool = True) -> set[str]:
    """Names the analyzed code needs and the deployment does not provide by itself; or those it
    reads and can do without."""
    wanted = {
        v["name"] for v in report.get("env_vars", []) if bool(v.get("required")) is required
    } - {"PORT", "APP_URL"}
    engines = {d.get("engine") for d in report.get("data_stores", [])}
    if engines & MANAGED_DATABASES.keys():
        wanted -= DATABASE_VARIABLES
    return wanted - set(CACHE_ENV) if engines & MANAGED_CACHES else wanted


def newest_report(db: Session, project_id: uuid.UUID) -> dict[str, Any]:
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
    # a sealed value is new every time somebody saves one, so its text tells them apart
    secret = ",".join(f"{v.name}{v.sealed_value or ''}" for v in variables if v.kind == "secret")
    return uuid.uuid5(uuid.NAMESPACE_URL, f"{plain}|{secret}|{version_id}").hex


def read_variables(db: Session, environment_id: uuid.UUID, user: User) -> VariablesRead:
    environment, _ = environment_for(db, environment_id, user, "details")
    rows = variables_in_use(db, environment)
    live = live_deployment(db, environment.id)
    running = (live.config or {}).get("variables_fingerprint") if live else None
    report, there = newest_report(db, environment.project_id), {row.name for row in rows}
    missing = needed_variables(report) - there
    optional = needed_variables(report, required=False) - there
    return VariablesRead(
        variables=[VariableRead.model_validate(row) for row in rows],
        missing=sorted(missing),
        optional=sorted(optional),
        # the agent on a server puts no names into values yet
        suggested={
            name: one
            for name, one in suggest(sorted(missing | optional), report).items()
            if environment.server_id is None or one.is_made_up
        },
        pending=running is not None
        and running != config_fingerprint(rows, base_of(db, environment).secret_version_id),
    )


def update_variables(
    db: Session,
    environment_id: uuid.UUID,
    user: User,
    data: VariablesUpdateRequest,
    request: Request | None = None,
) -> VariablesRead:
    environment, project = environment_for(db, environment_id, user, "variables")
    not_a_copy(environment)
    limit_team(db, project.team_id, "variables")
    rows = {row.name: row for row in variables_of(db, environment.id)}
    removed = [name for name in dict.fromkeys(data.remove) if name in rows]

    values = {
        i.name: i.value.get_secret_value() if i.value is not None else make_up(i.name)
        for i in data.set
    }

    changes: dict[str, str | None] = {name: None for name in removed if rows[name].kind == "secret"}
    for item in data.set:
        if item.kind == "secret":
            changes[item.name] = values[item.name]
        elif item.name in rows and rows[item.name].kind == "secret":
            changes[item.name] = None  # the secret becomes a plain variable
    # AWS keeps the values, or they are sealed here for the one server that can read them
    server = server_of(db, environment)
    if changes and server is None:
        _write_secrets(db, environment, changes)

    for name in removed:
        db.delete(rows.pop(name))
    sealed = {
        i.name: _sealed(server, environment, i.name, values[i.name])
        for i in data.set
        if i.kind == "secret"
    }
    for item in data.set:
        row = rows.get(item.name)
        if row is None:
            row = EnvironmentVariable(environment_id=environment.id, name=item.name)
            db.add(row)
        # both columns before the flush: the table refuses a secret with a value
        row.plain_value = values[item.name] if item.kind == "plain" else None
        row.sealed_value = sealed.get(item.name)
        row.kind = item.kind
        row.updated_by = user.id
        row.updated_at = datetime.now(UTC)
    record(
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


def _sealed(server: Server | None, environment: Environment, name: str, value: str) -> str | None:
    if server is None:
        return None
    if server.status != "ACTIVE" or server.sealing_key is None:
        raise Conflict("Connect the server first: a secret is sealed with the server's own key.")
    return sealing.seal(server.sealing_key, value, sealing.context_of(environment.id, name))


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


def delete_secrets(db: Session, environment: Environment) -> None:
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
