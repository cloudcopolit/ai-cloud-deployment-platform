from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class PreviewRule(BaseModel):
    """Everything here is off until an admin turns it on for one environment of a project."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    on: bool = False
    # only pull requests into this branch, or with this label; None: all of them
    branch: str | None = Field(None, min_length=1, max_length=255)
    label: str | None = Field(None, min_length=1, max_length=50)
    most: int = Field(3, ge=1, le=10)  # at the same time
    days: int = Field(3, ge=1, le=14)  # after the last push
    monthly_budget_usd: float = Field(80, gt=0, le=1000)  # of each copy
    # its code may read the secret values of this environment
    with_secrets: bool = False


class StoredPreviews(PreviewRule):
    # whoever turned it on approved the plans of the copies in advance
    approved_by: UUID | None = None


class PullRequest(BaseModel):
    """What an environment knows about the pull request it was made for."""

    number: int
    title: str = Field(max_length=200)
    branch: str
    head: str  # the commit it shows, or tried to
    author: str | None = None


class PreviewRead(BaseModel):
    environment_id: UUID
    name: str
    copy_of: str
    pull_request: PullRequest
    pull_request_url: str
    expires_at: datetime
    # what became of the newest commit
    status: Literal["preparing", "running", "waits", "failed", "ending"]
    reason: str | None = None
    url: str | None = None
    deployment_id: UUID | None = None
    monthly_usd: float | None = None


class PreviewsRead(BaseModel):
    rule: PreviewRule
    # who approved the plans of copies in advance, while it is on
    approved_by: str | None = None
    # the live release came from here; None: there is nothing to copy yet
    repository: str | None = None
    # what a copy costs at the prices of today; None: a server of yours
    monthly_usd: float | None = None
    previews: list[PreviewRead]


def stored(value: dict) -> StoredPreviews:
    return StoredPreviews.model_validate(value or {})
