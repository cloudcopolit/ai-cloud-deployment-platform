"""Stopping an environment outside of its working hours, and starting it again (ADR-070). Short
steps, one at a time: the runner comes back for the next one instead of waiting ten minutes for a
database. What was planned is not touched: copies are set to none and scaling is suspended, and
OpenTofu manages neither."""

from __future__ import annotations

import logging
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.alerts import state as alerts
from app.core.errors import CloudPilotError
from app.deploy.aws import client
from app.models import AWSAccount, Environment
from app.modules.aws_accounts.access import customer_session
from app.modules.environments.lookup import in_progress, live_deployment
from app.modules.hours.schemas import stored
from app.modules.hours.service import should_run

logger = logging.getLogger("cloudpilot.deploy")

LEASE = timedelta(minutes=2)
SOON = timedelta(seconds=20)
AFTER_AN_ERROR = timedelta(minutes=10)
STARTS_WITHIN = timedelta(minutes=30)
AFTER_A_DEPLOYMENT = timedelta(hours=2)
_NO_SCALING = ("DynamicScalingInSuspended", "DynamicScalingOutSuspended")


def now() -> datetime:
    return datetime.now(UTC)


# ───────────────────────── AWS ─────────────────────────
def _set_copies(session: Any, outputs: dict[str, Any], *, running: bool) -> None:
    ecs, scaling = client(session, "ecs"), client(session, "application-autoscaling")
    cluster = outputs["cluster_name"]
    for service in (outputs.get("services") or {}).values():
        name, fewest = service["service_name"], int(service["min_tasks"])
        scaled = int(service["max_tasks"]) > fewest

        def suspend(yes: bool, name: str = name) -> None:
            scaling.register_scalable_target(
                ServiceNamespace="ecs",
                ScalableDimension="ecs:service:DesiredCount",
                ResourceId=f"service/{cluster}/{name}",
                SuspendedState=dict.fromkeys((*_NO_SCALING, "ScheduledScalingSuspended"), yes),
            )

        if scaled and not running:
            suspend(True)
        ecs.update_service(cluster=cluster, service=name, desiredCount=fewest if running else 0)
        if scaled and running:
            suspend(False)


def _copies_run(session: Any, outputs: dict[str, Any]) -> bool:
    services = [s["service_name"] for s in (outputs.get("services") or {}).values()]
    if not services:
        return True
    found = client(session, "ecs").describe_services(
        cluster=outputs["cluster_name"], services=services
    )["services"]
    return all(int(s.get("runningCount") or 0) >= int(s.get("desiredCount") or 0) for s in found)


def _database(session: Any, outputs: dict[str, Any]) -> str | None:
    """Its state, or None when the environment has no database."""
    name = outputs.get("database_identifier")
    if not name:
        return None
    found = client(session, "rds").describe_db_instances(DBInstanceIdentifier=name)["DBInstances"]
    return str(found[0]["DBInstanceStatus"])


def _start_database(session: Any, outputs: dict[str, Any]) -> bool:
    """Whether it takes connections already."""
    status = _database(session, outputs)
    if status == "stopped":
        client(session, "rds").start_db_instance(
            DBInstanceIdentifier=outputs["database_identifier"]
        )
    # backing-up, modifying and the like answer as well
    return status not in {"stopped", "stopping", "starting"}


def _stop_database(session: Any, outputs: dict[str, Any]) -> bool:
    """Whether it stops, or need not. AWS refuses it while a backup runs, for example."""
    status = _database(session, outputs)
    if status in {None, "stopped", "stopping"}:
        return True
    if status != "available":
        return False
    client(session, "rds").stop_db_instance(DBInstanceIdentifier=outputs["database_identifier"])
    return True


# ───────────────────────── by the clock ─────────────────────────
def _due(db: Session) -> Environment | None:
    """One whose state is not what its hours say. Nobody else takes it meanwhile."""
    at = now()
    rows = db.scalars(
        select(Environment)
        .where(
            Environment.archived_at.is_(None),
            Environment.aws_account_id.is_not(None),
            or_(Environment.hours["on"].as_boolean(), Environment.power != "ON"),
            or_(Environment.power_next_at.is_(None), Environment.power_next_at <= at),
        )
        .order_by(Environment.power_next_at.nulls_first())
        .with_for_update(skip_locked=True)
    ).all()
    found = next((e for e in rows if e.power != ("ON" if should_run(e, at) else "OFF")), None)
    if found is not None:
        found.power_next_at = at + LEASE
    db.commit()
    return found


def step(db: Session) -> bool:
    """One short step for one environment. False: every one is as it should be."""
    environment = _due(db)
    if environment is None:
        return False
    live = live_deployment(db, environment.id)
    current = in_progress(db, environment.id)
    if live is None:  # nothing runs that could be stopped
        _is(environment, "ON")
        environment.power_next_at = now() + AFTER_AN_ERROR
        db.commit()
        return True
    if current is not None and current.status != "AWAITING_APPROVAL":
        environment.power_next_at = now() + SOON  # a deployment is not interrupted
        db.commit()
        return True
    outputs = live.outputs or {}
    try:
        session = _session(db, environment, outputs)
        if should_run(environment, now()):
            _wake(environment, session, outputs)
        else:
            _sleep(db, environment, session, outputs)
    except (ClientError, BotoCoreError, CloudPilotError) as exc:
        _did_not_work(environment, exc)
    db.commit()
    return True


def _is(environment: Environment, power: str) -> None:
    if environment.power != power:
        environment.power, environment.power_since = power, now()
    environment.power_error = None
    environment.power_next_at = None if power in {"ON", "OFF"} else now() + SOON


def _wake(environment: Environment, session: Any, outputs: dict[str, Any]) -> None:
    if environment.power in {"OFF", "STOPPING"}:
        _is(environment, "STARTING")
    late = environment.power_since is not None and environment.power_since < now() - STARTS_WITHIN
    if not _start_database(session, outputs):
        waits_for = "Its database does not start."
    else:
        _set_copies(session, outputs, running=True)
        waits_for = "Its copies do not start."
        if _copies_run(session, outputs):
            _is(environment, "ON")
            return
    if late:  # a check from outside says it from here on
        _is(environment, "ON")
        environment.power_error = f"{waits_for} CloudPilot tried for half an hour."
        return
    environment.power_next_at = now() + SOON


def _sleep(db: Session, environment: Environment, session: Any, outputs: dict[str, Any]) -> None:
    if environment.power != "STOPPING":
        _set_copies(session, outputs, running=False)
        _is(environment, "STOPPING")
    if not stored(environment.hours).database or _stop_database(session, outputs):
        _is(environment, "OFF")
        alerts.close_all(db, environment.id)  # nothing runs that could be wrong


def _did_not_work(environment: Environment, exc: Exception) -> None:
    if isinstance(exc, ClientError):
        reason = f"AWS refused it: {exc.response['Error']['Code']}."
    else:
        reason = exc.message if isinstance(exc, CloudPilotError) else "AWS did not answer."
    logger.warning("power step failed: %s", reason)
    environment.power_error = reason[:300]
    environment.power_next_at = now() + AFTER_AN_ERROR


def _session(db: Session, environment: Environment, outputs: dict[str, Any]) -> Any:
    account = db.get(AWSAccount, environment.aws_account_id)
    assert account is not None  # noqa: S101 - only environments on AWS get here
    here = f"{account.default_region}:{account.aws_account_id}"
    cluster = outputs.get("cluster_name")
    resources = [
        f"arn:aws:ecs:{here}:service/{cluster}/*",
        f"arn:aws:rds:{here}:db:{outputs.get('database_identifier') or '-'}",
        f"arn:aws:application-autoscaling:{here}:scalable-target/*",
    ]
    return customer_session(
        account,
        purpose="power",
        actions=[
            "ecs:UpdateService",
            "ecs:DescribeServices",
            "application-autoscaling:RegisterScalableTarget",
            "rds:DescribeDBInstances",
            "rds:StopDBInstance",
            "rds:StartDBInstance",
        ],
        resources=resources,
    )


# ───────────────────────── for a deployment ─────────────────────────
def wake_for(
    db: Session,
    environment_id: uuid.UUID,
    session: Any,
    *,
    timeout_s: float = 1500,
    poll_s: float = 15,
) -> bool:
    """Before a release or an end: AWS changes no database that is stopped. False when it did not
    start in time. It stays on for two hours after that."""
    environment = db.get_one(Environment, environment_id)
    if stored(environment.hours).on:
        latest = now() + AFTER_A_DEPLOYMENT
        environment.awake_until = max(environment.awake_until or latest, latest)
    if environment.power == "ON":
        db.commit()
        return True
    live = live_deployment(db, environment.id)
    outputs = (live.outputs or {}) if live else {}
    _is(environment, "STARTING")
    environment.power_next_at = now() + timedelta(seconds=timeout_s) + LEASE
    db.commit()
    deadline = time.monotonic() + timeout_s
    while not _start_database(session, outputs):
        if time.monotonic() > deadline:
            return False
        time.sleep(poll_s)
    if outputs.get("cluster_name"):
        _set_copies(session, outputs, running=True)
    _is(environment, "ON")
    db.commit()
    return True
