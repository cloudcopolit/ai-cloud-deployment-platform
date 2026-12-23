"""Alerts of an environment, and the channels of a team."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.alerts import send, tell
from app.alerts.kinds import TOPICS, Topic
from app.core import audit, box
from app.core.config import settings
from app.core.errors import BadRequest, Forbidden, NotFound, ServiceUnavailable, UpstreamError
from app.core.permissions import Permission, access_to, require
from app.models import Alert, NotificationChannel, Project, SiteCheck, User
from app.modules.alerts.schemas import (
    AlertRead,
    AlertsRead,
    ChannelCreate,
    ChannelCreated,
    ChannelKind,
    ChannelRead,
    ChannelsRead,
    ChannelUpdate,
    SiteCheckRead,
    SlackRequest,
)
from app.modules.environments.lookup import environment_for, live_deployment
from app.modules.environments.settings import merged

MOST_CHANNELS = 20
SLACK_AUTHORIZE = "https://slack.com/oauth/v2/authorize"
SLACK_ACCESS = "https://slack.com/api/oauth.v2.access"
SLACK_HOOKS = "https://hooks.slack.com/"
# what travels through Slack and back is sealed for this and nothing else
_STATE = uuid.UUID("5b7a4c1e-0c9d-4f0e-9a53-2f6f1f1f3c11")


def list_alerts(db: Session, environment_id: uuid.UUID, user: User) -> AlertsRead:
    environment, _ = environment_for(db, environment_id, user)
    rows = db.scalars(
        select(Alert)
        .where(Alert.environment_id == environment.id)
        .order_by((Alert.status == "OPEN").desc(), Alert.opened_at.desc())
        .limit(50)
    ).all()
    read = [AlertRead.model_validate(row) for row in rows]
    wanted = merged(environment.size, environment.settings, {}).alerts  # type: ignore[arg-type]
    live = live_deployment(db, environment.id)
    has = bool(live and (live.config.get("variables") or {}).get("alarms"))
    check = db.get(SiteCheck, environment.id)
    return AlertsRead(
        open=[a for a in read if a.status == "OPEN"],
        past=[a for a in read if a.status == "CLOSED"],
        site=SiteCheckRead.model_validate(check) if check else None,
        waits_for_deployment=wanted.resources and environment.server_id is None and not has,
    )


# ───────────────────────── channels ─────────────────────────
def available() -> list[ChannelKind]:
    found: list[ChannelKind] = []
    if settings.smtp_host and settings.mail_from:
        found.append("EMAIL")
    if box.is_ready() and settings.slack_client_id and settings.slack_client_secret:
        found.append("SLACK")
    if box.is_ready():
        found.append("WEBHOOK")
    return found


def list_channels(db: Session, team_id: uuid.UUID, user: User) -> ChannelsRead:
    """Everybody sees where news goes, never the address itself."""
    whole = "team" in require(db, user, team_id).permissions
    query = select(NotificationChannel).where(
        NotificationChannel.team_id == team_id, NotificationChannel.removed_at.is_(None)
    )
    if not whole:  # somebody of one client has their own e-mail
        query = query.where(NotificationChannel.user_id == user.id)
    rows = db.scalars(query.order_by(NotificationChannel.created_at))
    possible = available()
    return ChannelsRead(
        channels=[ChannelRead.model_validate(row) for row in rows],
        available=possible if whole else [kind for kind in possible if kind == "EMAIL"],
    )


def _allowed_to_add(
    db: Session, team_id: uuid.UUID, user: User, kind: ChannelKind, project_id: uuid.UUID | None
) -> None:
    # one's own inbox is one's own business; a channel shows news to people outside CloudPilot
    needed: Permission = "view" if kind == "EMAIL" else "connections"
    require(db, user, team_id, needed)
    if kind not in available():
        raise ServiceUnavailable(f"This installation of CloudPilot does not offer {kind} yet.")
    if project_id is not None:
        project = db.get(Project, project_id)
        if project is None or project.team_id != team_id or project.status != "ACTIVE":
            raise NotFound("Project not found.")
        access_to(db, user, team_id, project_id=project.id)
    there = db.scalars(
        select(NotificationChannel).where(
            NotificationChannel.team_id == team_id, NotificationChannel.removed_at.is_(None)
        )
    ).all()
    if len(there) >= MOST_CHANNELS:
        raise BadRequest(f"A team has at most {MOST_CHANNELS} channels. Remove one first.")
    if kind == "EMAIL" and any(c.user_id == user.id and c.project_id == project_id for c in there):
        raise BadRequest("You get e-mail about this already. Change what it is about instead.")


def _add(
    db: Session,
    team_id: uuid.UUID,
    user: User,
    kind: ChannelKind,
    name: str,
    topics: list[Topic],
    project_id: uuid.UUID | None,
    content: dict[str, str] | None,
    request: Request | None,
) -> NotificationChannel:
    channel_id = uuid.uuid4()
    channel = NotificationChannel(
        id=channel_id,
        team_id=team_id,
        kind=kind,
        name=name,
        topics=topics,
        project_id=project_id,
        user_id=user.id if kind == "EMAIL" else None,
        sealed=box.close(channel_id, content) if content else None,
        created_by=user.id,
    )
    db.add(channel)
    db.flush()
    _record(db, channel, user, "CHANNEL_ADDED", request, topics=topics)
    return channel


def _record(
    db: Session,
    channel: NotificationChannel,
    user: User,
    action: str,
    request: Request | None,
    **details: Any,
) -> None:
    audit.record(
        db,
        team_id=channel.team_id,
        action=action,
        target_type="channel",
        target_id=channel.id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={"channel": channel.name, "kind": channel.kind, **details},
    )


def add_channel(
    db: Session, team_id: uuid.UUID, user: User, data: ChannelCreate, request: Request | None
) -> ChannelCreated:
    _allowed_to_add(db, team_id, user, data.kind, data.project_id)
    if data.kind == "EMAIL":
        if not user.email:
            raise BadRequest("Your account has no e-mail address.")
        if data.url is not None:
            raise BadRequest("E-mail goes to the address of your account.")
        content, key, name = None, None, data.name or f"E-mail to {user.name or user.email}"
    else:
        if data.url is None or data.url.scheme != "https":
            raise BadRequest("A webhook needs an address that starts with https://.")
        key = send.new_key()
        content, name = {"url": str(data.url), "key": key}, data.name or str(data.url.host)
    channel = _add(
        db,
        team_id,
        user,
        data.kind,
        name[:80],
        data.topics,
        data.project_id,
        content,
        request,
    )
    db.commit()
    read = ChannelRead.model_validate(channel)
    return ChannelCreated(**read.model_dump(), signing_key=key)


def _channel_for(db: Session, channel_id: uuid.UUID, user: User) -> NotificationChannel:
    """One's own e-mail, or any channel for people who manage connections."""
    channel = db.get(NotificationChannel, channel_id)
    if channel is None or channel.removed_at is not None:
        raise NotFound("Channel not found.")
    access = access_to(db, user, channel.team_id)
    if channel.user_id != user.id and "connections" not in access.permissions:
        raise Forbidden("Only an admin or owner can change this channel.")
    return channel


def change_channel(
    db: Session, channel_id: uuid.UUID, user: User, data: ChannelUpdate, request: Request | None
) -> ChannelRead:
    channel = _channel_for(db, channel_id, user)
    if channel.topics != data.topics:
        channel.topics = list(data.topics)
        _record(db, channel, user, "CHANNEL_CHANGED", request, topics=data.topics)
    db.commit()
    return ChannelRead.model_validate(channel)


def remove_channel(db: Session, channel_id: uuid.UUID, user: User, request: Request | None) -> None:
    channel = _channel_for(db, channel_id, user)
    channel.removed_at, channel.sealed = datetime.now(UTC), None
    _record(db, channel, user, "CHANNEL_REMOVED", request)
    db.commit()


def test_channel(db: Session, channel_id: uuid.UUID, user: User) -> None:
    channel = _channel_for(db, channel_id, user)
    tell.test_message(db, channel, channel.team_id)
    db.commit()


# ───────────────────────── Slack ─────────────────────────
def _callback_url() -> str:
    return f"{settings.api_url}/slack/callback"


def start_slack(db: Session, team_id: uuid.UUID, user: User, data: SlackRequest) -> str:
    """Slack asks the person which channel, and gives an address that can write there and nothing
    else: no reading, no other channel."""
    _allowed_to_add(db, team_id, user, "SLACK", data.project_id)
    until = datetime.now(UTC) + timedelta(minutes=10)
    state = box.close(
        _STATE,
        {
            "user": str(user.id),
            "team": str(team_id),
            "project": str(data.project_id) if data.project_id else "",
            "topics": ",".join(data.topics),
            "until": until.isoformat(),
        },
    )
    query = {
        "client_id": settings.slack_client_id,
        "scope": "incoming-webhook",
        "redirect_uri": _callback_url(),
        "state": state,
    }
    return f"{SLACK_AUTHORIZE}?{urlencode(query)}"


def finish_slack(
    db: Session, user: User, code: str, state: str, request: Request | None
) -> uuid.UUID:
    """The team the channel belongs to now."""
    try:
        asked = box.open_box(_STATE, state)
    except (ValueError, ServiceUnavailable) as exc:
        raise BadRequest("Slack sent something back that we did not ask for.") from exc
    if datetime.fromisoformat(asked["until"]) < datetime.now(UTC):
        raise BadRequest("This took too long. Start again.")
    if asked["user"] != str(user.id):  # somebody else's link must not connect their channel here
        raise Forbidden("Somebody else started this.")
    team_id = uuid.UUID(asked["team"])
    project_id = uuid.UUID(asked["project"]) if asked["project"] else None
    topics = [topic for topic in TOPICS if topic in asked["topics"].split(",")]
    _allowed_to_add(db, team_id, user, "SLACK", project_id)
    hook = _slack_hook(code)
    channel = _add(
        db,
        team_id,
        user,
        "SLACK",
        f"{hook['channel']} in {hook['team']}"[:80],
        topics,
        project_id,
        {"url": hook["url"]},
        request,
    )
    tell.test_message(db, channel, team_id)
    db.commit()
    return team_id


def _slack_hook(code: str) -> dict[str, str]:
    try:
        answer = httpx.post(
            SLACK_ACCESS,
            data={
                "client_id": settings.slack_client_id,
                "client_secret": settings.slack_client_secret,
                "code": code,
                "redirect_uri": _callback_url(),
            },
            timeout=10,
        ).json()
        hook = answer["incoming_webhook"]
        found = {"url": hook["url"], "channel": hook["channel"], "team": answer["team"]["name"]}
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise UpstreamError("Slack did not connect the channel. Start again.") from exc
    if not found["url"].startswith(SLACK_HOOKS):
        raise UpstreamError("Slack answered with an unexpected address.")
    return found
