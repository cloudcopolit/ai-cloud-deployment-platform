from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.integrations.code import Host


class TrustCreate(BaseModel):
    """Runs of this repository on this branch or tag may deploy to the environment."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    repository_id: UUID  # one that is connected to the project
    # refs/heads/main or refs/tags/v*; a star stands for the rest of the name
    ref: str = Field(
        max_length=255, pattern=r"^refs/(heads|tags)/[A-Za-z0-9._/\-]*[A-Za-z0-9._\-*]$"
    )
    # the environment there that the job has to name
    job_environment: str | None = Field(None, min_length=1, max_length=255)


class TrustRead(BaseModel):
    id: UUID
    host: Host
    repository: str
    ref: str
    job_environment: str | None = None
    # it acts for this person, as long as they may deploy here
    created_by_name: str | None = None
    created_at: datetime
    last_used_at: datetime | None = None


class PipelineRepository(BaseModel):
    id: UUID
    host: Host
    name: str
    default_branch: str


class PipelinesRead(BaseModel):
    trusts: list[TrustRead]
    repositories: list[PipelineRepository]
    # what the step in the workflow needs
    api_url: str
    reference: str  # shop/production, as the command line names it


class PipelineSignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=20, max_length=8000)  # GitHub's or GitLab's, for this address
    # project/environment, or its id; needed when a run may deploy to more than one
    environment: str | None = Field(None, max_length=200)


class PipelineSignedIn(BaseModel):
    token: str
    environment_id: UUID
    expires_at: datetime
