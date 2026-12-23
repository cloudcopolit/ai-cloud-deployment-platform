from typing import Literal
from uuid import UUID

from cloudpilot_ai.assistant import Change
from pydantic import BaseModel, ConfigDict, Field

from app.modules.assistant.schemas import SuggestedChange


class AdviceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reading_id: UUID | None = None  # the answer of a server that was asked before


class AdviceRead(BaseModel):
    key: str
    kind: Literal["larger", "smaller", "hours"]
    title: str
    why: str
    wanted: list[Change]  # what to send back to have the plan made
    changes: list[SuggestedChange]  # the same for people
    monthly_before: float | None = None
    monthly_after: float | None = None
    not_possible: str | None = None


class AdviceList(BaseModel):
    """AWS answers at once; a server is asked, and the answer read again under ``reading_id``."""

    state: Literal["DONE", "WAITING", "FAILED"]
    reading_id: UUID | None = None
    message: str | None = None
    days: float = 0  # how much of the last week there are numbers for
    enough: bool = False
    advice: list[AdviceRead] = []


class AdviceUse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    changes: list[Change] = Field(min_length=1, max_length=4)


class AdviceUsed(BaseModel):
    deployment_id: UUID
