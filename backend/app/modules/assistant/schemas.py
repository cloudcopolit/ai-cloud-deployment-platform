from datetime import datetime
from typing import Literal
from uuid import UUID

from cloudpilot_ai.assistant.contracts import LookKind
from pydantic import BaseModel, ConfigDict, Field


class AskRequest(BaseModel):
    """About an environment, about one deployment of it, or about the team as a whole."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    question: str = Field(min_length=2, max_length=2000)
    team_id: UUID | None = None
    environment_id: UUID | None = None
    deployment_id: UUID | None = None
    # an earlier question of the same person that this one follows
    after: UUID | None = None


class StepRead(BaseModel):
    """What the assistant looked at, in words. What was found is not kept."""

    number: int
    kind: LookKind
    text: str
    failed: bool = False


class AnswerPage(BaseModel):
    page: str
    anchor: str
    title: str


class SuggestedChange(BaseModel):
    setting: str
    service: str | None = None
    before: str
    after: str


class SuggestionRead(BaseModel):
    """Becomes a plan when somebody asks for it. The plan is approved like every other one."""

    kind: Literal["settings", "go_back", "deploy_again"]
    why: str
    changes: list[SuggestedChange] = []
    # go_back: to this release
    commit_sha: str | None = None
    monthly_before: float | None = None
    monthly_after: float | None = None
    # what stops this person from using it; none: nothing does
    not_possible: str | None = None
    used_deployment_id: UUID | None = None


class AnswerRead(BaseModel):
    text: str
    certainty: Literal["shown", "likely", "unknown"]
    because: list[int]
    pages: list[AnswerPage]
    by_rules: bool
    suggestion: SuggestionRead | None = None


class QuestionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    thread_id: UUID
    environment_id: UUID | None
    deployment_id: UUID | None
    question: str
    about: str
    status: Literal["QUEUED", "THINKING", "LOOKING", "DONE", "FAILED"]
    steps: list[StepRead]
    answer: AnswerRead | None = None
    error_message: str | None = None
    created_at: datetime


class SuggestionUsed(BaseModel):
    """The deployment whose plan was asked for."""

    project_id: UUID
    deployment_id: UUID
