"""Shows what an application said and how it is doing, from where it runs. Nothing is kept."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import BadRequest, Conflict, UpstreamError
from app.models import AuditLog, Deployment, Environment, Project, Server, User
from app.modules.aws_accounts.access import customer_session
from app.modules.environments.lookup import (
    account_of,
    applied_deployment,
    environment_for,
    live_deployment,
    server_of,
)
from app.modules.observe import cloudwatch
from app.modules.observe.schemas import (
    MOST_LINES,
    Logs,
    LogsRequest,
    Metrics,
    MetricsRequest,
    Reading,
)
from app.servers import fleet, questions
from app.servers.plan import app_name

LOOK_IS_NOTED_FOR = timedelta(hours=1)


def _running(db: Session, environment: Environment) -> Deployment:
    """The release to look at. One that never became healthy is the most interesting of all."""
    found = live_deployment(db, environment.id) or applied_deployment(db, environment.id)
    if found is None:
        raise Conflict("Nothing runs in this environment yet.")
    return found


def _note_look(
    db: Session, environment: Environment, project: Project, user: User, request: Request | None
) -> None:
    """In a restricted environment the team can see who read the logs."""
    if not environment.restricted:
        return
    recent = select(AuditLog.id).where(
        AuditLog.team_id == project.team_id,
        AuditLog.action == "LOGS_READ",
        AuditLog.actor_user_id == user.id,
        AuditLog.target_id == str(environment.id),
        AuditLog.created_at > datetime.now(UTC) - LOOK_IS_NOTED_FOR,
    )
    if db.scalar(recent.limit(1)) is not None:
        return
    audit.record(
        db,
        team_id=project.team_id,
        action="LOGS_READ",
        target_type="environment",
        target_id=environment.id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={"environment": environment.name},
    )
    db.commit()


def _ask_server(
    db: Session, environment: Environment, user: User, kind: str, ask: BaseModel
) -> Reading:
    server = server_of(db, environment)
    if server is None or server.status != "ACTIVE":
        raise Conflict("The server of this environment is not connected any more.")
    question = {
        "app": app_name(environment),
        **ask.model_dump(mode="json", exclude={"health_checks"}),
    }
    others = [s for s in fleet.others_of(db, environment.id) if s.status == "ACTIVE"]
    asked = questions.ask(db, [server, *others], environment.id, user.id, kind, question)
    return Reading(state="WAITING", id=asked)


def _session(
    db: Session, environment: Environment, actions: list[str], resources: list[str]
) -> Any:
    return customer_session(
        account_of(db, environment), purpose="read", actions=actions, resources=resources
    )


def read_logs(
    db: Session,
    environment_id: uuid.UUID,
    user: User,
    ask: LogsRequest,
    request: Request | None = None,
) -> Reading:
    environment, project = environment_for(db, environment_id, user, "details")
    deployment = _running(db, environment)
    _note_look(db, environment, project, user, request)
    if environment.server_id is not None:
        return _ask_server(db, environment, user, "LOGS", ask)
    outputs = deployment.outputs or {}
    if not outputs.get("log_group"):
        raise BadRequest("A site made of files has no log: nothing of it runs.")
    account = account_of(db, environment)
    assert account is not None  # noqa: S101 - an environment has an account or a server
    where = account.default_region, account.aws_account_id
    session = _session(db, environment, *cloudwatch.log_permissions(outputs, *where))
    services = (deployment.config.get("variables") or {}).get("services") or {}
    without = [] if ask.health_checks else cloudwatch.health_check_words(services)
    try:
        return Reading(state="DONE", logs=cloudwatch.read_logs(session, outputs, ask, without))
    except (ClientError, BotoCoreError) as exc:
        raise _refused(exc) from exc


def read_metrics(
    db: Session, environment_id: uuid.UUID, user: User, ask: MetricsRequest
) -> Reading:
    environment, _ = environment_for(db, environment_id, user, "details")
    deployment = _running(db, environment)
    if environment.server_id is not None:
        return _ask_server(db, environment, user, "METRICS", ask)
    # CloudWatch knows no smaller permission for numbers than "read numbers"
    session = _session(db, environment, ["cloudwatch:GetMetricData"], ["*"])
    has_cache = bool((deployment.config.get("variables") or {}).get("cache"))
    cache = f"cp-{environment.id.hex[:8]}-cache-001" if has_cache else None
    try:
        found = cloudwatch.read_metrics(session, deployment.outputs or {}, cache, ask)
    except (ClientError, BotoCoreError) as exc:
        raise _refused(exc) from exc
    return Reading(state="DONE", metrics=found)


def _refused(exc: Exception) -> UpstreamError:
    code = exc.response["Error"]["Code"] if isinstance(exc, ClientError) else type(exc).__name__
    if code in {"AccessDenied", "AccessDeniedException"}:
        return UpstreamError(
            "The role in your AWS account does not allow CloudPilot to read this. Update the "
            "CloudPilot stack in your account with the current template."
        )
    return UpstreamError(f"CloudWatch did not answer ({code}). Try again in a moment.")


def collect(db: Session, reading_id: uuid.UUID, user: User) -> Reading:
    """The answer of the servers. It can be read once; after that CloudPilot no longer has it."""
    parts = questions.collect(db, reading_id, user.id)
    environment_for(db, parts[0].environment_id, user, "details")  # rights may have changed since
    if any(part.status in questions.WAITS for part in parts):
        return Reading(state="WAITING", id=reading_id)
    names = {
        part.server_id: "" if part is parts[0] else db.get_one(Server, part.server_id).name
        for part in parts
    }
    silent = [part for part in parts if part.status == "FAILED"]
    if len(silent) == len(parts):
        return Reading(state="FAILED", message=silent[0].message)
    said = [(names[p.server_id], p.answer) for p in parts if p.status == "DONE"]
    missing = ", ".join(names[part.server_id] or "the main server" for part in silent)
    message = f"Without {missing}: no answer from there." if missing else None
    if parts[0].kind == "LOGS":
        logs = merge_logs([Logs.model_validate(answer) for _, answer in said])
        return Reading(state="DONE", logs=logs, message=message)
    metrics = merge_metrics([(name, Metrics.model_validate(answer)) for name, answer in said])
    return Reading(state="DONE", metrics=metrics, message=message)


def merge_logs(found: list[Logs]) -> Logs:
    """The newest lines of all servers, in the order of time."""
    lines = sorted((line for logs in found for line in logs.lines), key=lambda line: line.at)
    more = any(logs.more for logs in found) or len(lines) > MOST_LINES
    return Logs(lines=lines[-MOST_LINES:], more=more)


def merge_metrics(found: list[tuple[str, Metrics]]) -> Metrics:
    """Each server has charts of its own; those of the others carry its name. Visitors are counted
    by the main one alone."""
    series = [
        line if not name else line.model_copy(update={"of": f"{line.of} on {name}"[:64]})
        for name, metrics in found
        for line in metrics.series
        if not name or line.of != "site"
    ]
    return Metrics(step_s=found[0][1].step_s, series=series[:100])
