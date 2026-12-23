from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.actors import Actor
from app.knowledge.pages import Language
from app.modules.billing.schemas import Amount
from app.modules.overview.schemas import Health


def _trimmed(value: str) -> str:
    if not (name := " ".join(value.split())):
        raise ValueError("give the client a name")
    return name


class ClientCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    report_language: Language = "en"

    _name = field_validator("name")(_trimmed)


class ClientUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(None, min_length=1, max_length=120)
    report_language: Language | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        return value if value is None else _trimmed(value)


class ClientProject(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str


class ClientPlace(BaseModel):
    """An AWS account or a server that only this client's projects may use."""

    kind: Literal["aws", "server"]
    id: UUID
    name: str


class ClientRead(BaseModel):
    id: UUID
    team_id: UUID
    name: str
    report_language: Language
    created_at: datetime
    projects: list[ClientProject]
    places: list[ClientPlace]
    # who was invited to this client only
    people: int
    running: int  # environments with a release
    open_alerts: int
    # what this month came to at AWS until now
    aws_usd: Amount


# ───────────────────────── the report of a month ─────────────────────────
class ReportRelease(BaseModel):
    at: datetime
    kind: Literal["release", "promotion", "rollback"]
    commit_sha: str
    message: str
    approved_by: Actor | None


class ReportEnvironment(BaseModel):
    id: UUID
    name: str
    size: Literal["development", "staging", "production"]
    # it runs, and the reader may not see more of it
    hidden: bool = False
    url: str | None = None
    place: ClientPlace | None = None
    health: Health | None = None
    # opened from outside once a minute; without that nobody can say how long it was away
    watched: bool = False
    outages: int = 0
    minutes_down: int = 0
    # of the time it ran in this month; None where that means nothing (not watched, or it sleeps)
    answered_percent: float | None = None
    releases: list[ReportRelease] = []
    failed: int = 0  # deployments that did not get there
    aws_usd: Amount | None = None  # None: not at AWS
    # AWS counted every day of it; False: plans estimated some of them
    aws_counted: bool = False


class ReportProject(BaseModel):
    id: UUID
    name: str
    description: str | None
    environments: list[ReportEnvironment]


class ReportRead(BaseModel):
    """A month for the people the team works for. What CloudPilot costs is not in it: that is
    between the team and us."""

    team: str
    client: str
    language: Language
    first: date
    last: date  # the last day it knows; earlier than the month's end while the month goes on
    projects: list[ReportProject]
    aws_usd: Amount | None


# ───────────────────────── handing a project over ─────────────────────────
class HandoverVariable(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    kind: Literal["plain", "secret"]


class HandoverRepository(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    owner: str
    name: str
    url: str


class HandoverEnvironment(BaseModel):
    id: UUID
    name: str
    size: Literal["development", "staging", "production"]
    url: str | None
    domain: str | None
    place: ClientPlace | None
    region: str | None
    commit_sha: str | None  # of the release that runs
    released_at: datetime | None
    architecture_id: UUID | None
    version_number: int | None
    monthly_usd: float | None
    variables: list[HandoverVariable]  # names, never a value
    kept: list[str]  # where its parts are when nobody uses CloudPilot any more


class HandoverRead(BaseModel):
    """What somebody needs who looks after a project from now on."""

    team: str
    client: str | None
    project: str
    description: str | None
    at: datetime
    repositories: list[HandoverRepository]
    environments: list[HandoverEnvironment]
