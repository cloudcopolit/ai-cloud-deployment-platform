from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

PartState = Literal["ok", "paused", "silent"]


class PartRead(BaseModel):
    """A part of CloudPilot, as customers know it."""

    key: str
    name: str
    state: PartState  # paused: by us; silent: its process has not been heard of
    note: str | None = None


class SaidRead(BaseModel):
    at: datetime
    text: str


class AnnouncementRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kind: Literal["INCIDENT", "MAINTENANCE"]
    title: str
    parts: list[str]
    said: list[SaidRead]
    starts_at: datetime
    ends_at: datetime | None


class StatusRead(BaseModel):
    at: datetime
    parts: list[PartRead]
    now: list[AnnouncementRead]
    planned: list[AnnouncementRead]
    past: list[AnnouncementRead]  # of the last 90 days
