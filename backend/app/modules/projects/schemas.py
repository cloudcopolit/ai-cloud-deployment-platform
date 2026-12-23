from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    client_id: UUID | None = None  # whom the team does it for


class ProjectUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=255)
    description: str | None = None
    # null: it belongs to no client any more
    client_id: UUID | None = None


class ProjectEnvironment(BaseModel):
    """Enough to lead there."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    size: Literal["development", "staging", "production"]


class ProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    team_id: UUID
    team_name: str | None = None
    client_id: UUID | None = None
    client_name: str | None = None
    name: str
    description: str | None = None
    status: str
    created_at: datetime
    updated_at: datetime
    repository_count: int = 0
    deployment_count: int = 0
    environments: list[ProjectEnvironment] = []
    # what the reader may do in it; only in the answer about one project
    permissions: list[str] | None = None
