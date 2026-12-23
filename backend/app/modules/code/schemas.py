from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ConnectionRead(BaseModel):
    id: UUID
    account_name: str
    user_id: UUID
    user_name: str | None
    # shows deployments at GitLab, and is told about pushes at once
    writes: bool
    repositories: int  # of this team that are read with it
    created_at: datetime


class CodeAccess(BaseModel):
    """GitLab, as far as this team and this person are concerned."""

    available: bool  # set up on this installation
    url: str
    mine: ConnectionRead | None
    others: list[ConnectionRead]


class ConnectStart(BaseModel):
    model_config = ConfigDict(extra="forbid")

    writes: bool = False
    # the page the person comes back to
    project_id: UUID | None = None


class ConnectAddress(BaseModel):
    url: str


class RemoteProject(BaseModel):
    """One that the person could connect."""

    path: str = Field(description="With its groups, for example shop/backend/api")
    url: str
    private: bool
