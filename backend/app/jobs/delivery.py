"""The worker's part of a delivery (ADR-050): wait for the repository's own checks, analyze the
new code, and show at its host what became of it. It reaches GitHub and GitLab and has no AWS
credentials;
starting and applying the deployment is the deploy runner's."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import CloudPilotError
from app.integrations.github_app import GitHubClient
from app.models import (
    Branch,
    Commit,
    Delivery,
    Deployment,
    Environment,
    Project,
    Repository,
    RepositoryAnalysis,
)
from app.models.deployment import IN_PROGRESS
from app.modules.delivery import service
from app.modules.delivery.progress import again, claim, end, is_held, is_too_old, move, now
from app.modules.delivery.schemas import stored
from app.modules.environments.lookup import design_source, live_deployment
from app.modules.repositories.hosts import client_for
from app.modules.repositories.service import upsert_commits

logger = logging.getLogger("cloudpilot.worker")

NO_CHECKS_AFTER = timedelta(seconds=60)  # a tool needs a moment to register its checks
LOOK_AT_BRANCH_EVERY = timedelta(minutes=5)

# what the host shows for each state of a deployment, in GitHub's words
SHOWN = {
    "AWAITING_APPROVAL": ("pending", "Waits for approval in CloudPilot"),
    "SUCCESS": ("success", "Live"),
    "FAILED": ("failure", "The deployment failed"),
    "TIMED_OUT": ("error", "The deployment took too long"),
    "BLOCKED": ("failure", "The plan breaks a rule of this environment"),
    "CANCELLED": ("inactive", "Cancelled"),
}


# ───────────────────────── steps ─────────────────────────
def _check(db: Session, delivery: Delivery, github: GitHubClient) -> None:
    environment = db.get_one(Environment, delivery.environment_id)
    rule = stored(environment.delivery)
    if not rule.wait_for_checks or delivery.from_pipeline:
        _analyze(db, delivery)
        return
    repository = db.get_one(Repository, delivery.repository_id)
    commit = db.get_one(Commit, delivery.commit_id)
    found = client_for(db, github, repository).checks(repository.owner, repository.name, commit.sha)
    wanted = [c for c in found if not rule.required_checks or c.name in rule.required_checks]
    delivery.checks = [{"name": c.name, "state": c.state} for c in wanted]
    db.commit()
    if failed := [c.name for c in wanted if c.state == "failed"]:
        names = ", ".join(failed[:5])
        end(db, delivery, "FAILED", f"Not deployed: {names} did not pass in the repository.")
        return
    waited = now() - delivery.created_at
    absent = set(rule.required_checks) - {c.name for c in wanted}
    waiting = sorted(absent | {c.name for c in wanted if c.state == "pending"})
    if waiting and is_too_old(delivery):
        end(
            db,
            delivery,
            "FAILED",
            f"Not deployed: {', '.join(waiting[:5])} did not finish within two hours.",
        )
    elif waiting or (not wanted and waited < NO_CHECKS_AFTER):
        again(db, delivery, 15, f"Waits for {', '.join(waiting[:5])}." if waiting else None)
    else:
        _analyze(db, delivery)


def _analyze(db: Session, delivery: Delivery) -> None:
    """Read the new code with the answers the customer gave for the code that runs now."""
    environment = db.get_one(Environment, delivery.environment_id)
    live = design_source(db, environment)
    earlier = db.get(RepositoryAnalysis, live.analysis_id) if live else None
    answers = (earlier.user_answers if earlier else None) or {}
    same = db.scalar(
        select(RepositoryAnalysis)
        .where(
            RepositoryAnalysis.commit_id == delivery.commit_id,
            RepositoryAnalysis.status.in_(["SUCCESS", "QUEUED", "RUNNING"]),
            RepositoryAnalysis.user_answers == answers,
        )
        .order_by(RepositoryAnalysis.created_at.desc())
        .limit(1)
    )
    if same is None:
        same = RepositoryAnalysis(
            repository_id=delivery.repository_id,
            commit_id=delivery.commit_id,
            status="QUEUED",
            branch_name=delivery.branch_name,
            requested_by=delivery.requested_by,
            user_answers=answers,
        )
        db.add(same)
        db.flush()
    delivery.analysis_id = same.id
    move(db, delivery, "ANALYZING")


def _what_blocks(report: dict[str, Any]) -> str:
    question = next((m["question"] for m in report.get("missing_info", []) if m["required"]), None)
    if question:
        return f"The new code raises a question only you can answer: {question}"
    found = next((b["message"] for b in report.get("blockers", [])), None)
    return found or "CloudPilot cannot deploy the new code; its analysis says why."


def _read_analysis(db: Session, delivery: Delivery, github: GitHubClient) -> None:
    analysis = db.get_one(RepositoryAnalysis, delivery.analysis_id, populate_existing=True)
    if analysis.status in {"QUEUED", "RUNNING"}:
        again(db, delivery, 2)
    elif analysis.status == "SUCCESS":
        move(db, delivery, "READY")
    elif analysis.status == "BLOCKED":
        end(db, delivery, "BLOCKED", _what_blocks(analysis.analysis_data or {}))
    else:
        end(db, delivery, "FAILED", analysis.error_message or "The new code was not analyzed.")


def _follow(db: Session, delivery: Delivery, github: GitHubClient) -> None:
    """Until the deployment has ended, and what follows from its end."""
    environment = db.get_one(Environment, delivery.environment_id)
    deployment = db.get_one(Deployment, delivery.deployment_id, populate_existing=True)
    rule = stored(environment.delivery)
    if rule.show_in_repository:
        _show(db, delivery, environment, deployment, github)
    status = deployment.status
    if status == "AWAITING_APPROVAL":
        again(db, delivery, 15)  # a person is not faster
    elif status in IN_PROGRESS:
        again(db, delivery, 4)
    elif status == "SUCCESS":
        end(db, delivery, "SUCCESS")
    elif deployment.error_code == "SUPERSEDED":
        end(db, delivery, "SUPERSEDED", deployment.error_message)
    elif deployment.error_code == "HEALTH_CHECK_FAILED" and rule.undo_failed:
        move(db, delivery, "UNDOING", deployment.error_message)
    else:
        end(db, delivery, "FAILED", deployment.error_message or f"The deployment is {status}.")


def _show(
    db: Session,
    delivery: Delivery,
    environment: Environment,
    deployment: Deployment,
    github: GitHubClient,
) -> None:
    """The same state on the page of the repository. Never a reason to stop a delivery."""
    state, words = SHOWN.get(deployment.status, ("in_progress", "CloudPilot is deploying"))
    if delivery.host_state in {state, "refused"}:
        return
    repository = db.get_one(Repository, delivery.repository_id)
    commit = db.get_one(Commit, delivery.commit_id)
    address, client = (repository.owner, repository.name), client_for(db, github, repository)
    try:
        if delivery.host_deployment_id is None:
            delivery.host_deployment_id = client.open_deployment(
                *address,
                commit.sha,
                branch=delivery.branch_name,
                environment=environment.name,
                production=environment.size == "production",
                temporary=environment.preview_of_id is not None,
            )
        page = f"{settings.frontend_url}/projects/{deployment.project_id}/deployments"
        shown = delivery.host_deployment_id is not None and client.set_deployment_state(
            *address,
            delivery.host_deployment_id,
            state=state,
            description=words,
            log_url=f"{page}/{deployment.id}",
            url=(deployment.outputs or {}).get("url"),
        )
    except CloudPilotError as exc:
        logger.info("the host did not take a deployment state: %s", exc.code)
        return  # the next look tries again
    # without the right to write, asking once is enough
    delivery.host_state = state if shown else "refused"
    db.commit()


STEPS = {"CHECKING": _check, "ANALYZING": _read_analysis, "DEPLOYING": _follow}


def advance(db: Session, github: GitHubClient) -> bool:
    """One step of one delivery. False: none is due."""
    delivery = claim(db, tuple(STEPS))
    if delivery is None:
        return False
    # what is being deployed already is followed to its end
    if delivery.status != "DEPLOYING" and is_held(db, delivery):
        return True
    try:
        STEPS[delivery.status](db, delivery, github)
    except CloudPilotError as exc:  # the host is busy, away, or refuses
        db.rollback()
        if is_too_old(delivery):
            end(db, delivery, "FAILED", exc.message)
        else:
            again(db, delivery, 60, exc.message)
    return True


# ───────────────────────── repositories without a webhook ─────────────────────────
def look_at_branches(db: Session, github: GitHubClient) -> int:
    """Without the GitHub App nobody tells CloudPilot about a push for sure, so it looks at the
    branches that environments follow. Returns how many it looked at."""
    due = or_(
        Environment.branch_checked_at.is_(None),
        Environment.branch_checked_at < now() - LOOK_AT_BRANCH_EVERY,
    )
    environments = db.scalars(
        select(Environment)
        .join(Project, Project.id == Environment.project_id)
        .where(
            Environment.archived_at.is_(None),
            Project.status == "ACTIVE",
            Environment.delivery["on_push"].as_boolean(),
            due,
        )
        .order_by(Environment.branch_checked_at.nulls_first())
        .limit(5)
        .with_for_update(skip_locked=True, of=Environment)
    ).all()
    for environment in environments:
        environment.branch_checked_at = now()
    db.commit()
    looked = 0
    for environment in environments:
        repository = service.live_repository(db, environment.id)
        if repository is None or service.hears_every_push(repository):
            continue
        looked += 1
        name = str(stored(environment.delivery).branch)
        try:
            head = client_for(db, github, repository).list_commits(
                repository.owner, repository.name, name, 1
            )
        except CloudPilotError as exc:
            logger.info("cannot read a followed branch: %s", exc.code)
            continue
        branch = db.scalar(
            select(Branch).where(Branch.repository_id == repository.id, Branch.name == name)
        )
        if branch is None or not head:
            continue
        [commit] = upsert_commits(db, repository, branch, head)
        live = live_deployment(db, environment.id)
        if live is None or live.commit_id != commit.id:
            service.follow(db, environment, repository, commit, name)
        db.commit()
    return looked
