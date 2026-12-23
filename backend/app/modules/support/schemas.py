from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ConsentGive(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hours: Literal[1, 24, 72]


class VisitRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    staff_login: str
    reason: str
    opened_at: datetime
    ended_at: datetime | None
    expires_at: datetime


class SupportRead(BaseModel):
    """Whether CloudPilot's staff may look at the team's pages now, and who did."""

    until: datetime | None  # None: nobody may
    given_by: str | None
    visits: list[VisitRead]


class DoorKey(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(max_length=100)


class Entered(BaseModel):
    team_id: UUID
