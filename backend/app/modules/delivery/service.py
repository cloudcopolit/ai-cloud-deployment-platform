"""Rules of delivery and what every push led to. Nothing here talks to AWS: the worker follows
the checks and the analysis, the deploy runner starts the deployment (ADR-050)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import settings
from app.core.errors import BadRequest, Conflict, NotFound
from app.integrations.github_app import GitHubClient
from app.models import Branch, Commit, Delivery, Deployment, Environment, Project, Repository, User
from app.models.delivery import OPEN_DELIVERIES
from app.modules.delivery.schemas import (
    DeliveryCheck,
    DeliveryOverview,
    DeliveryRead,
    DeliveryRequest,
    DeliveryRule,
    stored,
)
from app.modules.environments.lookup import environment_for, live_deployment, not_a_copy
from app.modules.repositories.service import resolve_commit

RECENT = 15
# before the deploy runner takes it, a newer commit makes an older one pointless
REPLACEABLE = ("CHECKING", "ANALYZING", "READY")


def live_repository(db: Session, environment_id: uuid.UUID) -> Repository | None:
    live = live_deployment(db, environment_id)
    return db.get(Repository, live.repository_id) if live else None


def hears_every_push(repository: Repository) -> bool:
    """GitHub repeats what we missed. GitLab stops telling us after some failures, so its branches
    are looked at as well."""
    return repository.access_mode == "GITHUB_APP" and bool(settings.github_webhook_secret)


def has_webhook(repository: Repository) -> bool:
    return hears_every_push(repository) or repository.hook_id is not None


# ───────────────────────── reading ─────────────────────────
def _read(delivery: Delivery, commit: Commit, deployment: Deployment | None) -> DeliveryRead:
    return DeliveryRead(
        id=delivery.id,
        environment_id=delivery.environment_id,
        status=delivery.status,
        terminal=delivery.status not in OPEN_DELIVERIES,
        reason=delivery.reason,
        branch=delivery.branch_name,
        commit_sha=commit.sha,
        commit_message=commit.message.split("\n", 1)[0][:200],
        checks=[DeliveryCheck.model_validate(check) for check in delivery.checks],
        automatic=delivery.requested_by is None,
        analysis_id=delivery.analysis_id,
        repository_id=delivery.repository_id,
        deployment_id=delivery.deployment_id,
        deployment_status=deployment.status if deployment else None,
        created_at=delivery.created_at,
        completed_at=delivery.completed_at,
    )


def _overview(db: Session, environment: Environment) -> DeliveryOverview:
    rule = stored(environment.delivery)
    repository = live_repository(db, environment.id)
    rows = db.execute(
        select(Delivery, Commit, Deployment)
        .join(Commit, Commit.id == Delivery.commit_id)
        .outerjoin(Deployment, Deployment.id == Delivery.deployment_id)
        .where(Delivery.environment_id == environment.id)
        .order_by(Delivery.created_at.desc(), Delivery.id.desc())
        .limit(RECENT)
    ).all()
    approver = db.get(User, rule.approved_by) if rule.approved_by else None
    branches = (
        db.scalars(
            select(Branch.name).where(Branch.repository_id == repository.id).order_by(Branch.name)
        ).all()
        if repository
        else []
    )
    return DeliveryOverview(
        rule=DeliveryRule.model_validate(rule.model_dump(exclude={"approved_by"})),
        approved_by=(approver.name or approver.email or "an admin") if approver else None,
        repository=f"{repository.owner}/{repository.name}" if repository else None,
        host=repository.host if repository else None,
        branches=list(branches),
        has_webhook=bool(repository and has_webhook(repository)),
        recent=[_read(*row) for row in rows],
    )


def get_delivery(db: Session, environment_id: uuid.UUID, user: User) -> DeliveryOverview:
    environment, _ = environment_for(db, environment_id, user)
    return _overview(db, environment)


# ───────────────────────── the rule ─────────────────────────
def get_one(db: Session, delivery_id: uuid.UUID, user: User) -> DeliveryRead:
    delivery = db.get(Delivery, delivery_id)
    if delivery is None:
        raise NotFound("Delivery not found.")
    environment_for(db, delivery.environment_id, user)
    deployment = db.get(Deployment, delivery.deployment_id) if delivery.deployment_id else None
    return _read(delivery, db.get_one(Commit, delivery.commit_id), deployment)


def set_rule(
    db: Session,
    environment_id: uuid.UUID,
    user: User,
    rule: DeliveryRule,
    request: Request | None = None,
) -> DeliveryOverview:
    """The person who allows plans without a look is recorded as the one who approves them, and
    the permission ends when that person is no longer an admin of the team."""
    environment, project = environment_for(db, environment_id, user, "environments")
    not_a_copy(environment)
    before = stored(environment.delivery)
    stands = rule.approval != "always" or rule.undo_failed
    after = before.model_copy(
        update={**rule.model_dump(), "approved_by": user.id if stands else None}
    )
    environment.delivery = after.model_dump(mode="json")
    changed = {
        name: value for name, value in rule.model_dump().items() if value != getattr(before, name)
    }
    if not rule.on_push:
        _supersede(db, environment.id, "Deploying on push was turned off.", only_pushes=True)
    audit.record(
        db,
        team_id=project.team_id,
        action="DELIVERY_RULE_CHANGED",
        target_type="environment",
        target_id=environment.id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={"environment": environment.name, "changed": changed},
    )
    db.commit()
    return _overview(db, environment)


# ───────────────────────── new code ─────────────────────────
def _supersede(
    db: Session, environment_id: uuid.UUID, reason: str, *, only_pushes: bool = False
) -> None:
    query = select(Delivery).where(
        Delivery.environment_id == environment_id, Delivery.status.in_(REPLACEABLE)
    )
    if only_pushes:
        query = query.where(Delivery.requested_by.is_(None))
    for older in db.scalars(query.with_for_update()):
        older.status, older.reason = "SUPERSEDED", reason
        older.completed_at = datetime.now(UTC)


def stop(db: Session, environment_id: uuid.UUID, reason: str) -> None:
    """Nothing new comes to this environment any more. The caller commits."""
    _supersede(db, environment_id, reason)


def follow(
    db: Session, environment: Environment, repository: Repository, commit: Commit, branch: str
) -> bool:
    """Take a commit nobody asked for by hand, unless it came last time already."""
    latest = db.scalar(
        select(Delivery.commit_id)
        .where(Delivery.environment_id == environment.id)
        .order_by(Delivery.created_at.desc(), Delivery.id.desc())
        .limit(1)
    )
    if latest == commit.id:
        return False
    queue(db, environment, repository, commit, branch)
    return True


def queue(
    db: Session,
    environment: Environment,
    repository: Repository,
    commit: Commit,
    branch: str,
    *,
    requested_by: uuid.UUID | None = None,
) -> Delivery:
    """Start the way of a commit into an environment. The caller commits."""
    _supersede(db, environment.id, f"Commit {commit.sha[:7]} is newer.")
    now = datetime.now(UTC)
    delivery = Delivery(
        environment_id=environment.id,
        repository_id=repository.id,
        commit_id=commit.id,
        branch_name=branch,
        requested_by=requested_by,
        status="CHECKING",
        next_at=now,
        created_at=now,
    )
    db.add(delivery)
    db.flush()
    return delivery


def follow_push(db: Session, repository: Repository, branch: str, commit: Commit) -> int:
    """Queue a commit for every environment whose rule follows this branch. An environment
    follows the repository its live deployment came from. The caller commits."""
    environments = db.scalars(
        select(Environment)
        .join(Project, Project.id == Environment.project_id)
        .where(
            Environment.project_id == repository.project_id,
            Environment.archived_at.is_(None),
            Project.status == "ACTIVE",
            Environment.delivery["on_push"].as_boolean(),
            Environment.delivery["branch"].as_string() == branch,
        )
    ).all()
    queued = 0
    for environment in environments:
        source = live_repository(db, environment.id)
        if source is not None and source.id == repository.id:
            queued += follow(db, environment, repository, commit, branch)
    return queued


def deliver_now(
    db: Session,
    github: GitHubClient,
    environment_id: uuid.UUID,
    user: User,
    data: DeliveryRequest,
) -> DeliveryRead:
    """Bring a commit of the branch, without waiting for a push. The same checks and the same
    approval apply."""
    environment, project = environment_for(db, environment_id, user, "deploy")
    if project.status != "ACTIVE":
        raise Conflict("The project is archived; it accepts no new work.")
    repository = live_repository(db, environment.id)
    if repository is None:
        raise BadRequest(
            f"Nothing runs in {environment.name} yet. Deploy it once from an architecture; after "
            "that, new code follows the design you approved."
        )
    branch = stored(environment.delivery).branch or repository.default_branch
    commit = resolve_commit(db, github, repository, branch, data.commit_sha)
    # a pipeline is like a push: the rule of the environment says whether a person has to look
    pipeline = user.token is not None and user.token.environment_id is not None
    delivery = queue(
        db, environment, repository, commit, branch, requested_by=None if pipeline else user.id
    )
    delivery.from_pipeline = pipeline
    db.commit()
    return _read(delivery, commit, None)
