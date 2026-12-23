from datetime import datetime
from typing import Annotated, Any, Literal, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

At = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]


class WorkingHours(BaseModel):
    """Off until an admin turns it on. Outside of these hours nothing of the environment runs and
    nobody can open it; its data stays."""

    model_config = ConfigDict(extra="forbid")

    on: bool = False
    timezone: str = Field("UTC", max_length=64)
    days: list[int] = Field(default=[1, 2, 3, 4, 5], min_length=1, max_length=7)  # Monday is 1
    start: At = "08:00"
    end: At = "20:00"
    # stop the database as well; it needs several minutes to start again
    database: bool = True

    @field_validator("timezone")
    @classmethod
    def _known(cls, name: str) -> str:
        try:
            ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError, OSError):
            raise ValueError("Choose a time zone by its name, for example Africa/Cairo.") from None
        return name

    @field_validator("days")
    @classmethod
    def _week(cls, days: list[int]) -> list[int]:
        if any(not 1 <= day <= 7 for day in days):
            raise ValueError("Days are numbers from 1, Monday, to 7, Sunday.")
        return sorted(set(days))

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.start >= self.end:
            raise ValueError("It has to stop later on the same day than it starts.")
        return self


class AwakeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hours: int = Field(3, ge=1, le=24)


class HoursRead(BaseModel):
    rule: WorkingHours
    # only where CloudPilot pays by the hour: an AWS account
    possible: bool
    power: Literal["ON", "STOPPING", "OFF", "STARTING"]
    # by its hours, or because somebody works late
    should_run: bool
    since: datetime | None = None
    error: str | None = None
    awake_until: datetime | None = None
    next_change: datetime | None = None
    # what a month costs less with this rule, at the prices of today
    saves_usd: float | None = None


def stored(value: dict[str, Any] | None) -> WorkingHours:
    return WorkingHours.model_validate(value or {})
