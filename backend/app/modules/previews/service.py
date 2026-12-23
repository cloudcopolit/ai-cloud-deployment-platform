"""Copies of an environment for pull requests (ADR-068): the rule of the environment they are made
from, and what exists. Making and removing them is the worker's work (app/jobs/previews.py)."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import Conflict, NotFound
from app.core.permissions import get_project_for_user
from app.models import Delivery, Deployment, Environment, Repository, User
from app.models.delivery import OPEN_DELIVERIES
from app.modules.delivery.service import live_repository
from app.modules.environments.lookup import environment_for, live_deployment, not_a_copy
from app.modules.environments.service import estimate_settings
from app.modules.environments.settings import EnvironmentSettings, defaults, merged
from app.modules.previews.schemas import (
    PreviewRead,
    PreviewRule,
    PreviewsRead,
    PullRequest,
    StoredPreviews,
    stored,
)


def now() -> datetime:
    return datetime.now(UTC)


def previews_of(db: Session, environment_id: uuid.UUID) -> Sequence[Environment]:
    return db.scalars(
        select(Environment)
        .where(Environment.preview_of_id == environment_id, Environment.archived_at.is_(None))
        .order_by(Environment.created_at.desc())
    ).all()


def settings_of(base: Environment, rule: PreviewRule) -> EnvironmentSettings:
    """The smallest size, open to the same people as the environment it copies. A copy keeps no
    backups and no last snapshot: what is in it was never meant to stay."""
    like = merged(base.size, base.settings, {})  # type: ignore[arg-type]
    small = defaults("development")
    return small.model_copy(
        update={
            "access": like.access,
            "allowed_cidrs": like.allowed_cidrs,
            "egress_ports": like.egress_ports,
            "log_days": 3,
            "monthly_budget_usd": rule.monthly_budget_usd,
        }
    )


# ───────────────────────── the rule ─────────────────────────
def set_rule(
    db: Session,
    environment_id: uuid.UUID,
    user: User,
    rule: PreviewRule,
    request: Request | None = None,
) -> PreviewsRead:
    """Whoever turns it on approves the plans of the copies in advance: anything that passes every
    rule and stays within the budget. That ends with this person's role."""
    environment, project = environment_for(db, environment_id, user, "environments")
    not_a_copy(environment)
    if rule.on:
        other = db.scalar(
            select(Environment.name).where(
                Environment.project_id == project.id,
                Environment.id != environment.id,
                Environment.archived_at.is_(None),
                Environment.previews["on"].as_boolean(),
            )
        )
        if other is not None:
            raise Conflict(f"Pull requests of this project get a copy of {other} already.")
    before = stored(environment.previews)
    after = StoredPreviews(**rule.model_dump(), approved_by=user.id if rule.on else None)
    environment.previews = after.model_dump(mode="json")
    environment.previews_checked_at = None
    changed = {n: v for n, v in rule.model_dump().items() if v != getattr(before, n)}
    audit.record(
        db,
        team_id=project.team_id,
        action="PREVIEW_RULE_CHANGED",
        target_type="environment",
        target_id=environment.id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={"environment": environment.name, "changed": changed},
    )
    db.commit()
    return read(db, environment_id, user)


# ───────────────────────── reading ─────────────────────────
def read(db: Session, environment_id: uuid.UUID, user: User) -> PreviewsRead:
    environment, _ = environment_for(db, environment_id, user)
    rule = stored(environment.previews)
    repository = live_repository(db, environment.id)
    approver = db.get(User, rule.approved_by) if rule.approved_by else None
    price = None
    if environment.server_id is None:
        wanted = settings_of(environment, rule).model_dump()
        price = estimate_settings(db, environment.id, user, wanted).monthly_usd
    return PreviewsRead(
        rule=PreviewRule.model_validate(rule.model_dump(exclude={"approved_by"})),
        approved_by=(approver.name or approver.email or "an admin") if approver else None,
        repository=f"{repository.owner}/{repository.name}" if repository else None,
        monthly_usd=price,
        previews=[_preview(db, one, environment.name) for one in previews_of(db, environment.id)],
    )


def of_project(db: Session, project_id: uuid.UUID, user: User) -> list[PreviewRead]:
    """All of them, with the name of the environment they were made from."""
    get_project_for_user(db, user, project_id)
    bases = db.scalars(
        select(Environment)
        .where(
            Environment.project_id == project_id,
            Environment.archived_at.is_(None),
            Environment.preview_of_id.is_(None),
        )
        .order_by(Environment.created_at)
    ).all()
    return [_preview(db, one, base.name) for base in bases for one in previews_of(db, base.id)]


def _address(repository: Repository, number: int) -> str:
    kind = "-/merge_requests" if repository.host == "GITLAB" else "pull"
    return f"{repository.url}/{kind}/{number}"


def _preview(db: Session, environment: Environment, copy_of: str) -> PreviewRead:
    assert environment.expires_at is not None  # noqa: S101 - set when a copy is made
    latest = db.scalar(
        select(Delivery)
        .where(Delivery.environment_id == environment.id)
        .order_by(Delivery.created_at.desc(), Delivery.id.desc())
        .limit(1)
    )
    deployment = (
        db.get(Deployment, latest.deployment_id) if latest and latest.deployment_id else None
    )
    repository = db.get_one(Repository, latest.repository_id) if latest else None
    live = live_deployment(db, environment.id)
    pull = PullRequest.model_validate(environment.preview)
    state, reason = _state(environment, latest, deployment)
    return PreviewRead(
        environment_id=environment.id,
        name=environment.name,
        copy_of=copy_of,
        pull_request=pull,
        pull_request_url=_address(repository, pull.number) if repository else "",
        expires_at=environment.expires_at,
        status=state,
        reason=reason,
        url=(live.outputs or {}).get("url") if live else None,
        deployment_id=deployment.id if deployment else None,
        monthly_usd=(live.cost_estimate or {}).get("monthly_total") if live else None,
    )


def _state(
    environment: Environment, latest: Delivery | None, deployment: Deployment | None
) -> tuple[str, str | None]:
    if has_ended(environment):
        return "ending", None
    if deployment is not None and deployment.status == "AWAITING_APPROVAL":
        return "waits", "The plan needs a person's approval."
    if latest is None or latest.status in OPEN_DELIVERIES:
        return "preparing", latest.reason if latest else None
    if latest.status == "SUCCESS":
        return "running", None
    return "failed", latest.reason


def has_ended(environment: Environment) -> bool:
    return environment.expires_at is not None and environment.expires_at <= now()


# ───────────────────────── how long ─────────────────────────
def keep(
    db: Session, environment_id: uuid.UUID, user: User, request: Request | None = None
) -> PreviewRead:
    """As many days from now as the rule gives after a push."""
    environment, project = environment_for(db, environment_id, user, "deploy")
    if environment.preview_of_id is None:
        raise NotFound("This environment is not the copy for a pull request.")
    if has_ended(environment):
        raise Conflict("It is being removed already. Push to the pull request to get a new one.")
    base = db.get_one(Environment, environment.preview_of_id)
    rule = stored(base.previews)
    environment.expires_at = now() + timedelta(days=rule.days)
    audit.record(
        db,
        team_id=project.team_id,
        action="PREVIEW_KEPT",
        target_type="environment",
        target_id=environment.id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={"environment": environment.name, "until": environment.expires_at.isoformat()},
    )
    db.commit()
    return _preview(db, environment, base.name)


def end_now(
    db: Session, environment_id: uuid.UUID, user: User, request: Request | None = None
) -> None:
    """Remove it before its time. A new push to the pull request makes another one."""
    environment, project = environment_for(db, environment_id, user, "deploy")
    if environment.preview_of_id is None:
        raise NotFound("This environment is not the copy for a pull request.")
    environment.expires_at = now()
    db.get_one(Environment, environment.preview_of_id).previews_checked_at = None
    audit.record(
        db,
        team_id=project.team_id,
        action="PREVIEW_ENDED",
        target_type="environment",
        target_id=environment.id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={"environment": environment.name, "reason": "Asked for by hand."},
    )
    db.commit()
