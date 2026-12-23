from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

from app.alerts.kinds import TOPICS, Kind, Topic

ChannelKind = Literal["EMAIL", "SLACK", "WEBHOOK"]
Topics = Annotated[list[Topic], Field(min_length=1, max_length=len(TOPICS))]


class AlertRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kind: Kind
    subject: str
    status: Literal["OPEN", "CLOSED"]
    message: str
    opened_at: datetime
    closed_at: datetime | None


class SiteCheckRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    checked_at: datetime | None
    result: str | None


class AlertsRead(BaseModel):
    open: list[AlertRead]
    past: list[AlertRead]  # the newest first
    # how the last look from outside went; nothing while it is off
    site: SiteCheckRead | None
    # alarms in the AWS account are asked for, and the running release does not have them yet
    waits_for_deployment: bool


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("topics", check_fields=False)
    @classmethod
    def _in_order(cls, topics: list[Topic] | None) -> list[Topic] | None:
        return topics and [t for t in TOPICS if t in topics]


class ChannelCreate(_Strict):
    """E-mail goes to whoever asks for it. Slack is connected with /slack instead."""

    kind: Literal["EMAIL", "WEBHOOK"]
    name: str | None = Field(None, min_length=1, max_length=80)
    url: HttpUrl | None = None
    project_id: UUID | None = None
    topics: Topics = ["alerts", "approvals", "failures"]


class ChannelUpdate(_Strict):
    topics: Topics


class ChannelRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kind: ChannelKind
    name: str
    user_id: UUID | None
    project_id: UUID | None
    topics: list[Topic]
    last_sent_at: datetime | None
    last_error: str | None
    created_at: datetime


class ChannelCreated(ChannelRead):
    # signs every message to a webhook; shown only now
    signing_key: str | None = None


class ChannelsRead(BaseModel):
    channels: list[ChannelRead]
    # what this installation can do
    available: list[ChannelKind]


class SlackRequest(_Strict):
    project_id: UUID | None = None
    topics: Topics = ["alerts", "approvals", "failures"]


class SlackStart(BaseModel):
    # where the browser goes; Slack asks which channel
    url: str
