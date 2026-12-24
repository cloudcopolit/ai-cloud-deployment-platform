from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class LineChange(BaseModel):
    line: int
    before: str
    after: str
    reads: str | None = None  # the variable it reads from now on


class ProposedFile(BaseModel):
    """A file CloudPilot would change or add. ``patch`` is what `git apply` takes."""

    path: str
    kind: Literal["fix", "dockerfile"]
    why: str
    lines: list[LineChange] = []
    patch: str


class Proposal(BaseModel):
    files: list[ProposedFile]
    # problems in the code for which there is no rule; the assistant can explain them
    left: list[str] = []
    into: str | None = None  # the branch the pull request is for
    can_open: bool = False
    why_not: str | None = None


class Design(BaseModel):
    model_config = ConfigDict(extra="forbid")

    architecture_id: UUID
    version_number: int = Field(ge=1)


class PullRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paths: list[str] = Field(default_factory=list, max_length=60)
    # the Terraform code of a design, into the folder "infrastructure"
    infrastructure: Design | None = None


class PullRequestCreated(BaseModel):
    url: str
