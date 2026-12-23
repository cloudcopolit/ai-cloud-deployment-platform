"""Writes messages for the channels of a team. Nothing is sent here: a message is a row that is
saved together with what it tells about, and a worker sends it (app.alerts.send). So a process
without internet can tell, and a mail server that is down delays nothing."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.alerts.kinds import Topic
from app.core.config import settings
from app.models import (
    Deployment,
    Environment,
    Notification,
    NotificationChannel,
    Project,
    TeamMember,
)

_TOPIC: dict[str, Topic] = {
    "ALERT_OPENED": "alerts",
    "ALERT_CLOSED": "alerts",
    "APPROVAL_NEEDED": "approvals",
    "DEPLOYMENT_FAILED": "failures",
    "DEPLOYMENT_DONE": "releases",
    "INVOICE_READY": "billing",
    "INVOICE_DUE": "billing",
    "INVOICE_LATE": "billing",
    "BUDGET": "billing",
}


def _tell(
    db: Session,
    environment: Environment,
    project: Project,
    event: str,
    title: str,
    text: str,
    path: str,
    facts: dict[str, Any] | None = None,
) -> None:
    of_another_client = (
        select(TeamMember.user_id)
        .where(
            TeamMember.team_id == NotificationChannel.team_id,
            TeamMember.user_id == NotificationChannel.user_id,
            TeamMember.client_id.is_not(None),
            TeamMember.client_id.is_distinct_from(project.client_id),
        )
        .exists()
    )
    channels = db.scalars(
        select(NotificationChannel).where(
            NotificationChannel.team_id == project.team_id,
            # the inbox of somebody who was invited to one client
            or_(NotificationChannel.kind != "EMAIL", ~of_another_client),
            NotificationChannel.removed_at.is_(None),
            NotificationChannel.topics.contains([_TOPIC[event]]),
            or_(
                NotificationChannel.project_id.is_(None),
                NotificationChannel.project_id == project.id,
            ),
        )
    )
    message = {
        "title": title,
        "text": text,
        "url": f"{settings.frontend_url}/projects/{project.id}{path}",
        "project": project.name,
        "environment": environment.name,
        **(facts or {}),
    }
    for channel in channels:
        db.add(
            Notification(
                channel_id=channel.id, environment_id=environment.id, event=event, message=message
            )
        )


def about_team(db: Session, team_id: uuid.UUID, event: str, message: dict[str, str]) -> None:
    """Something that concerns the team and no single environment. The caller commits."""
    channels = db.scalars(
        select(NotificationChannel).where(
            NotificationChannel.team_id == team_id,
            NotificationChannel.removed_at.is_(None),
            NotificationChannel.project_id.is_(None),
            NotificationChannel.topics.contains([_TOPIC[event]]),
            # those who may pay get a mail anyway, and nobody else reads about money by mail
            NotificationChannel.kind != "EMAIL",
        )
    )
    for channel in channels:
        db.add(Notification(channel_id=channel.id, event=event, message=message))


def alert(db: Session, environment: Environment, event: str, text: str) -> None:
    project = db.get_one(Project, environment.project_id)
    place = f"{project.name} / {environment.name}"
    title = f"{place}: {'something is wrong' if event == 'ALERT_OPENED' else 'fine again'}"
    path = f"/environments/{environment.id}?tab=alerts"
    _tell(db, environment, project, event, title, text, path)


# a deployment's new state -> event, how it is said
_STATES = {
    "AWAITING_APPROVAL": ("APPROVAL_NEEDED", "a plan waits for approval"),
    "SUCCESS": ("DEPLOYMENT_DONE", "deployed"),
    "DESTROYED": ("DEPLOYMENT_DONE", "destroyed"),
    "BLOCKED": ("DEPLOYMENT_FAILED", "the plan breaks a rule"),
    "FAILED": ("DEPLOYMENT_FAILED", "the deployment failed"),
    "TIMED_OUT": ("DEPLOYMENT_FAILED", "the deployment stopped answering"),
    "DESTROY_FAILED": ("DEPLOYMENT_FAILED", "destroying is not complete"),
}


def deployment(db: Session, d: Deployment) -> None:
    """A deployment came to rest. The caller commits."""
    if d.status not in _STATES:
        return
    event, said = _STATES[d.status]
    environment = db.get_one(Environment, d.environment_id)
    if environment.preview_of_id is not None and d.status != "AWAITING_APPROVAL":
        return  # its pull request on GitHub says it, to the people who work on it
    project = db.get_one(Project, environment.project_id)
    summary = d.plan_summary or {}
    text = {
        "APPROVAL_NEEDED": f"{summary.get('destroy', 0)} removed, {summary.get('replace', 0)} "
        f"replaced, {summary.get('change', 0)} changed, {summary.get('add', 0)} new. Nothing "
        "changes until somebody approves it.",
        "DEPLOYMENT_DONE": "The application answers."
        if d.status == "SUCCESS"
        else "Nothing of it is left.",
    }.get(event, d.error_message or "The page of the deployment says why.")
    commit = (d.config or {}).get("commit_sha")
    _tell(
        db,
        environment,
        project,
        event,
        f"{project.name} / {environment.name}: {said}",
        text,
        f"/deployments/{d.id}",
        {"deployment_id": str(d.id), "status": d.status, "commit": commit},
    )


def test_message(db: Session, channel: NotificationChannel, team_id: uuid.UUID) -> Notification:
    """Something to look for right after connecting a channel."""
    row = Notification(
        channel_id=channel.id,
        event="TEST",
        message={
            "title": "CloudPilot can reach you here",
            "text": "This is a test. Messages about your environments will look like this.",
            "url": f"{settings.frontend_url}/team/{team_id}?tab=notifications",
        },
    )
    db.add(row)
    return row


def stop_telling(
    db: Session, *, team_id: uuid.UUID | None = None, user_id: uuid.UUID | None = None
) -> None:
    """Somebody left the team, closed their account, or the team ended. The caller commits."""
    if team_id is None and user_id is None:
        raise ValueError("whose channels?")
    gone = update(NotificationChannel).where(NotificationChannel.removed_at.is_(None))
    if team_id is not None:
        gone = gone.where(NotificationChannel.team_id == team_id)
    if user_id is not None:
        gone = gone.where(NotificationChannel.user_id == user_id)
    db.execute(gone.values(removed_at=func.now(), sealed=None))
