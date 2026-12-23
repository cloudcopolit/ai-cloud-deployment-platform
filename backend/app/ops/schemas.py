from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.switches import Part
from app.modules.teams.schemas import GITHUB_LOGIN
from app.ops.permissions import StaffRole


class Reasoned(BaseModel):
    """Every change says why. The team it touches can read it."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(..., min_length=5, max_length=300)


# ───────────────────────── staff ─────────────────────────
class Me(BaseModel):
    id: UUID
    login: str
    name: str | None
    role: str
    permissions: list[str]


class StaffRead(BaseModel):
    id: UUID
    login: str
    name: str | None
    role: str
    added_by: str | None
    created_at: datetime
    signed_in_at: datetime | None


class StaffAdd(Reasoned):
    login: str = Field(..., pattern=GITHUB_LOGIN)
    role: StaffRole


class StaffChangeRole(Reasoned):
    role: StaffRole


class ChangeRead(BaseModel):
    """Something that waits for a second person, or did."""

    id: UUID
    kind: str
    text: str
    reason: str
    status: str
    asked_by: str
    decided_by: str | None
    created_at: datetime
    expires_at: datetime
    may_decide: bool


class Outcome(BaseModel):
    """What an action led to: done, or waiting for a second person."""

    done: bool
    change_id: UUID | None = None


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agree: bool


class StaffEntry(BaseModel):
    id: UUID
    created_at: datetime
    staff: str | None
    action: str
    target_type: str
    target_id: str | None
    team_id: UUID | None
    team_name: str | None
    reason: str | None
    details: dict[str, Any]


class StaffLog(BaseModel):
    entries: list[StaffEntry]
    next: str | None


class LogCheck(BaseModel):
    intact: bool
    first_changed: UUID | None


# ───────────────────────── customers ─────────────────────────
class CustomerRow(BaseModel):
    id: UUID
    name: str
    created_at: datetime
    plan: str | None
    paused: bool
    members: int
    projects: int
    live_environments: int
    last_work_at: datetime | None


class CustomerPage(BaseModel):
    customers: list[CustomerRow]
    next: str | None


class CustomerMember(BaseModel):
    name: str | None
    email: str | None
    github_login: str | None
    role: str


class CustomerLimit(BaseModel):
    key: str
    plan: int | None
    override: int | None
    until: datetime | None
    used: int | None


class CustomerConnection(BaseModel):
    kind: Literal["aws", "server", "repository"]
    name: str
    status: str
    seen_at: datetime | None


class CustomerEnvironment(BaseModel):
    id: UUID
    project: str
    name: str
    place: str | None
    status: str | None  # of its latest deployment
    monthly_usd: float | None


class CustomerRead(BaseModel):
    id: UUID
    name: str
    created_at: datetime
    plan: str | None
    paying: bool
    paused_at: datetime | None
    paused_reason: str | None
    members: list[CustomerMember]
    limits: list[CustomerLimit]
    connections: list[CustomerConnection]
    environments: list[CustomerEnvironment]
    failures: list[WorkRow]
    ai_usd_30_days: float
    ai_calls_30_days: int


class LimitSet(Reasoned):
    key: str = Field(..., max_length=48)
    value: int = Field(..., ge=0, le=100_000)
    days: int = Field(..., ge=1, le=365)


# ───────────────────────── work ─────────────────────────
WorkKind = Literal["analysis", "deployment", "delivery"]
WorkState = Literal["waiting", "running", "failed", "done"]


class WorkRow(BaseModel):
    kind: WorkKind
    id: UUID
    team_id: UUID
    team: str
    project: str
    environment: str | None
    commit: str
    status: str
    state: WorkState
    stuck: bool
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    attempts: int | None
    process: str | None
    error_code: str | None
    error: str | None
    can_stop: bool
    can_retry: bool


class WorkStep(BaseModel):
    name: str
    status: str
    started_at: datetime | None
    completed_at: datetime | None
    error_code: str | None
    error: str | None


class WorkRead(BaseModel):
    work: WorkRow
    steps: list[WorkStep]
    repository: str
    place: str | None
    asked_by: str | None  # a person's name, or None when a rule did
    plan: dict[str, int] | None  # how many resources it adds, changes, removes
    sessions: list[str]  # names of the sessions in the customer's CloudTrail


# ───────────────────────── platform ─────────────────────────
class Queue(BaseModel):
    name: str
    waiting: int
    running: int
    stuck: int
    oldest_waiting_s: int | None


class Step(BaseModel):
    name: str
    teams: int


class Overview(BaseModel):
    teams: int
    new_teams_7_days: int
    active_teams_7_days: int
    live_environments: int
    managed_monthly_usd: float
    deployments_24h: int
    failed_24h: int
    queues: list[Queue]
    servers_online: int
    servers_offline: int
    funnel: list[Step]
    switched_off: list[str]


class ServerRow(BaseModel):
    id: UUID
    team_id: UUID
    team: str
    name: str
    status: str
    online: bool
    seen_at: datetime | None
    agent_version: str | None
    system: str | None


class AiUse(BaseModel):
    name: str
    calls: int
    failed: int
    input_tokens: int
    output_tokens: int
    usd: float | None  # None: no price is configured for some of it
    average_ms: int | None


class AiFailure(BaseModel):
    provider: str
    outcome: str
    calls: int
    last_at: datetime


class AiRead(BaseModel):
    days: int
    total: AiUse
    by_model: list[AiUse]
    by_task: list[AiUse]
    by_team: list[AiUse]
    failures: list[AiFailure]


class SwitchRead(BaseModel):
    key: Part
    name: str
    when_off: str
    on: bool
    except_teams: list[TeamName]
    note: str | None
    changed_by: str | None
    changed_at: datetime | None


class TeamName(BaseModel):
    id: UUID
    name: str


class SwitchSet(Reasoned):
    on: bool
    # teams for which it is the other way round
    except_teams: list[UUID] = Field(default=[], max_length=200)
    note: str | None = Field(None, max_length=300)


CustomerRead.model_rebuild()
SwitchRead.model_rebuild()
