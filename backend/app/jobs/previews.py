"""Copies of an environment for pull requests: made for the open ones, brought up to date with
every push, and removed when they are closed or their time is over (ADR-068). It compares what
the host has with what exists, so a message from there that got lost costs minutes, not a copy that
stays forever. No AWS here: building and removing is the deploy runner's work."""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta

from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session, aliased

from app.core import audit
from app.core.config import settings
from app.core.errors import CloudPilotError
from app.core.switches import is_on, is_paused
from app.deploy import sharing
from app.deploy.jobs import CANCELLABLE, close
from app.integrations.github_app import GitHubClient, PullRequestInfo
from app.models import Branch, Delivery, Deployment, Environment, Project, Repository
from app.modules.delivery import service as deliveries
from app.modules.delivery.schemas import StoredRule
from app.modules.deployments.decisions import start_destroying
from app.modules.environments import place
from app.modules.environments.lookup import applied_deployment, in_progress
from app.modules.environments.service import put_away
from app.modules.previews.schemas import PullRequest, StoredPreviews, stored
from app.modules.previews.service import has_ended, now, previews_of, settings_of
from app.modules.repositories.hosts import client_for
from app.modules.repositories.service import upsert_commits

logger = logging.getLogger("cloudpilot.worker")

LOOK_EVERY = timedelta(minutes=5)
SOON = timedelta(minutes=1)  # while something is being removed
DESTROY_AGAIN_AFTER = timedelta(minutes=30)
MOST_ATTEMPTS = 6


def look(db: Session, github: GitHubClient) -> int:
    """Every environment whose pull requests are due. Returns how many it looked at."""
    copy = aliased(Environment)
    copies = exists().where(copy.preview_of_id == Environment.id, copy.archived_at.is_(None))
    due = db.scalars(
        select(Environment.id)
        .where(
            Environment.archived_at.is_(None),
            or_(Environment.previews["on"].as_boolean(), copies),
            or_(
                Environment.previews_checked_at.is_(None),
                Environment.previews_checked_at < now() - LOOK_EVERY,
            ),
        )
        .order_by(Environment.previews_checked_at.nulls_first())
        .limit(5)
        .with_for_update(skip_locked=True)
    ).all()
    for id_ in due:
        db.get_one(Environment, id_).previews_checked_at = now()
    db.commit()
    for id_ in due:
        try:
            _bring_in_line(db, github, id_)
        except CloudPilotError as exc:
            db.rollback()
            logger.info("previews are not up to date: %s", exc.code)
    return len(due)


def _bring_in_line(db: Session, github: GitHubClient, base_id: uuid.UUID) -> None:
    base = db.get_one(Environment, base_id)
    project = db.get_one(Project, base.project_id)
    rule = stored(base.previews)
    repository = deliveries.live_repository(db, base.id)
    pulls = _open_ones(db, github, rule, project, repository)
    for environment in previews_of(db, base.id):
        _one(db, github, base, project, repository, environment, pulls)
    copies = previews_of(db, base.id)
    if pulls and repository is not None:
        here = {(one.preview or {}).get("number") for one in copies}
        room = rule.most - len(copies)
        for pull in pulls.values():
            if pull.number in here or room <= 0 or _was_here(db, base, pull):
                continue
            _make(db, github, base, project, repository, rule, pull)
            room -= 1
    if any(has_ended(one) for one in previews_of(db, base.id)):
        base.previews_checked_at = now() - LOOK_EVERY + SOON
        db.commit()


def _open_ones(
    db: Session,
    github: GitHubClient,
    rule: StoredPreviews,
    project: Project,
    repository: Repository | None,
) -> dict[int, PullRequestInfo] | None:
    """The pull requests that get a copy, the newest first. None: nobody can say at the moment,
    so what exists stays."""
    if not rule.on or repository is None or project.status != "ACTIVE":
        return {}
    if is_paused(db, project.team_id) or not is_on(db, "delivery", project.team_id):
        return None
    try:
        found = client_for(db, github, repository).open_pull_requests(
            repository.owner, repository.name
        )
    except CloudPilotError as exc:
        logger.info("cannot read the pull requests: %s", exc.code)
        return None
    return {
        pull.number: pull
        for pull in found
        # code of a fork is a stranger's: it gets no copy, whatever the rule says
        if pull.same_repository
        and (rule.branch is None or pull.into == rule.branch)
        and (rule.label is None or rule.label.lower() in {n.lower() for n in pull.labels})
    }


def _was_here(db: Session, base: Environment, pull: PullRequestInfo) -> bool:
    """A copy of exactly this commit existed and its time was over, or somebody removed it."""
    return (
        db.scalar(
            select(Environment.id)
            .where(
                Environment.preview_of_id == base.id,
                Environment.archived_at.is_not(None),
                Environment.preview["number"].as_integer() == pull.number,
                Environment.preview["head"].as_string() == pull.head,
            )
            .limit(1)
        )
        is not None
    )


# ───────────────────────── one copy ─────────────────────────
def _about(pull: PullRequestInfo) -> dict[str, object]:
    return PullRequest(
        number=pull.number,
        title=pull.title[:200],
        branch=pull.branch,
        head=pull.head,
        author=pull.author,
    ).model_dump()


def _bring(
    db: Session,
    github: GitHubClient,
    environment: Environment,
    repository: Repository,
    pull: PullRequestInfo,
) -> None:
    """The newest commit starts its way into the copy, like a push into any environment."""
    branch = db.scalar(
        select(Branch).where(Branch.repository_id == repository.id, Branch.name == pull.branch)
    )
    if branch is None:
        branch = Branch(repository_id=repository.id, name=pull.branch)
        db.add(branch)
        db.flush()
    code = client_for(db, github, repository)
    info = code.get_commit(repository.owner, repository.name, pull.head)
    [commit] = upsert_commits(db, repository, branch, [info])
    deliveries.queue(db, environment, repository, commit, pull.branch)


def _free_name(db: Session, project: Project, number: int) -> str:
    taken = set(db.scalars(select(Environment.name).where(Environment.project_id == project.id)))
    names = (f"{kind}-{number}" for kind in ("pr", "preview", "copy", "pull"))
    return next(name for name in names if name not in taken)


def _make(
    db: Session,
    github: GitHubClient,
    base: Environment,
    project: Project,
    repository: Repository,
    rule: StoredPreviews,
    pull: PullRequestInfo,
) -> None:
    environment = Environment(
        id=uuid.uuid4(),
        project_id=project.id,
        name=_free_name(db, project, pull.number),
        size="development",
        settings=settings_of(base, rule).model_dump(),
        restricted=base.restricted,
        preview_of_id=base.id,
        preview=_about(pull),
        expires_at=now() + timedelta(days=rule.days),
        delivery=StoredRule(
            wait_for_checks=False, approval="within_rules", approved_by=rule.approved_by
        ).model_dump(mode="json"),
    )
    db.add(environment)
    db.flush()
    place.move(
        db,
        environment,
        project,
        aws_account_id=base.aws_account_id,
        server_id=base.server_id,
    )
    _bring(db, github, environment, repository, pull)
    _note(db, project, environment, "PREVIEW_CREATED", {"copy_of": base.name})
    db.commit()


def _one(
    db: Session,
    github: GitHubClient,
    base: Environment,
    project: Project,
    repository: Repository | None,
    environment: Environment,
    pulls: dict[int, PullRequestInfo] | None,
) -> None:
    about = environment.preview or {}
    pull = pulls.get(int(about["number"])) if pulls is not None else None
    if has_ended(environment):
        # a push while it still stands: it lives on
        if pull is None or pull.head == about["head"] or _is_going(db, environment):
            _remove(db, github, project, environment)
            return
    elif pulls is not None and pull is None:
        reason = "The pull request was closed, or it no longer fits the rule."
        environment.expires_at = now()
        _note(db, project, environment, "PREVIEW_ENDED", {"reason": reason})
        db.commit()
        _remove(db, github, project, environment)
        return
    if pull is None or repository is None:
        return
    if pull.head != about["head"]:
        environment.expires_at = now() + timedelta(days=stored(base.previews).days)
        _bring(db, github, environment, repository, pull)
    if (fresh := _about(pull)) != about:
        environment.preview = fresh
    db.commit()


def _is_going(db: Session, environment: Environment) -> bool:
    newest = applied_deployment(db, environment.id)
    return newest is not None and newest.status.startswith("DESTROY")


def _remove(db: Session, github: GitHubClient, project: Project, environment: Environment) -> None:
    """The next step of removing it. It is called again until nothing is left."""
    deliveries.stop(db, environment.id, "The copy for this pull request is being removed.")
    current = in_progress(db, environment.id)
    if current is not None:
        if current.status in CANCELLABLE:
            close(db, current, code="SUPERSEDED", message="The copy is being removed.")
            db.commit()
        else:  # it is being built or removed; both come to an end
            return
    newest = applied_deployment(db, environment.id)
    if newest is None:
        _say_goodbye(db, github, environment)
        sharing.leave(db, environment.id)
        put_away(db, environment)
        environment.server_port = None  # for the next one
        _note(db, project, environment, "ENVIRONMENT_ARCHIVED", {})
        db.commit()
    elif newest.status != "DESTROY_FAILED" or _may_try_again(newest):
        start_destroying(db, environment, project, newest, reason="Its time was over.")
        db.commit()


def _may_try_again(newest: Deployment) -> bool:
    waited = newest.completed_at is None or newest.completed_at < now() - DESTROY_AGAIN_AFTER
    return waited and (newest.attempts or 0) < MOST_ATTEMPTS


def _say_goodbye(db: Session, github: GitHubClient, environment: Environment) -> None:
    """The page of the pull request stops offering an address that is gone."""
    shown = db.execute(
        select(Delivery, Repository)
        .join(Repository, Repository.id == Delivery.repository_id)
        .where(Delivery.environment_id == environment.id, Delivery.host_deployment_id.is_not(None))
    ).all()
    for delivery, repository in shown:
        if delivery.host_state in {"inactive", "refused"}:
            continue
        try:
            client_for(db, github, repository).set_deployment_state(
                repository.owner,
                repository.name,
                delivery.host_deployment_id or "",
                state="inactive",
                description="Removed",
                log_url=f"{settings.frontend_url}/projects/{environment.project_id}/environments",
                url=None,
            )
        except CloudPilotError as exc:
            logger.info("the host did not take a deployment state: %s", exc.code)
            return
        delivery.host_state = "inactive"


def _note(
    db: Session,
    project: Project,
    environment: Environment,
    action: str,
    details: dict[str, object],
) -> None:
    number = (environment.preview or {}).get("number")
    audit.record(
        db,
        team_id=project.team_id,
        action=action,
        target_type="environment",
        target_id=environment.id,
        details={"environment": environment.name, "pull_request": number, **details},
    )
