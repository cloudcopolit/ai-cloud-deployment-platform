from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.core.actors import Actor
from app.modules.deployments.schemas import DeploymentEnvironment, DeploymentSummary, YourDecision


class Health(BaseModel):
    """What CloudPilot knows, not what it hopes: without a check from outside nobody has looked."""

    state: Literal["healthy", "failing", "unwatched", "nothing_runs", "asleep"]
    # since when it fails, or sleeps
    since: datetime | None = None
    checked_at: datetime | None = None
    result: str | None = None


class RunningRelease(BaseModel):
    deployment_id: UUID
    commit_sha: str
    at: datetime
    by: Actor


class EnvironmentOverview(BaseModel):
    """An environment with what an operator asks first."""

    environment: DeploymentEnvironment
    team_id: UUID
    project_id: UUID
    project_name: str
    on: Literal["aws", "server"] | None
    url: str | None
    health: Health
    release: RunningRelease | None
    # there was one, and all of it was removed
    removed_at: datetime | None
    # of what runs now; nothing on a server, where nothing is paid to AWS
    monthly_usd: float | None
    open_alerts: int
    # a deployment that is not finished
    open_deployment_id: UUID | None
    open_deployment_status: str | None


class WaitingPlan(DeploymentSummary):
    project_name: str
    access: Literal["private", "public"]
    plan_summary: dict | None
    monthly_change: float | None
    your_decision: YourDecision


class Attention(BaseModel):
    kind: Literal["alert", "failed", "silent"]
    environment: DeploymentEnvironment
    project_id: UUID
    project_name: str
    text: str
    since: datetime
    # for "failed": the deployment
    deployment_id: UUID | None = None


class RecentDeployment(DeploymentSummary):
    project_name: str


class OverviewRead(BaseModel):
    waiting: list[WaitingPlan]
    attention: list[Attention]
    environments: list[EnvironmentOverview]
    recent: list[RecentDeployment]


CrewKey = Literal[
    "ORCHESTRATOR",
    "ANALYSIS",
    "DOCKERFILE",
    "REPAIR",
    "ARCHITECTURE",
    "TERRAFORM",
    "REVIEW",
    "BUILD",
    "DEPLOYMENT",
    "SERVER",
    "DELIVERY",
    "WATCH",
    "ASSISTANT",
]


class CrewMember(BaseModel):
    """What a part of CloudPilot did in the last 30 days."""

    key: CrewKey
    done: int
    last_at: datetime | None = None
    working: bool = False
