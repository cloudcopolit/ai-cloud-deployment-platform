"""What agents and CloudPilot say to each other. The same shapes are in go/internal/agent."""

from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.observe.schemas import Logs, Metrics
from app.servers.facts import Facts

Key = Annotated[str, Field(pattern=r"^[A-Za-z0-9+/]{43}=$")]  # 32 bytes in base64
Line = Annotated[str, Field(max_length=2000)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class JoinRequest(_Strict):
    token: str = Field(max_length=100)
    public_key: Key
    sealing_key: Key
    version: str = Field(max_length=32)
    facts: Facts


class Joined(BaseModel):
    server_id: UUID
    name: str
    # what orders have to be signed with
    signing_key: str


class Doing(_Strict):
    """Averages of the last minutes, in percent of what something may use."""

    cpu: float = Field(ge=0)
    memory: float = Field(ge=0)
    disk: float = Field(ge=0)  # now
    down: int = Field(ge=0, le=60)  # minutes with fewer copies than there should be


class AppDoing(_Strict):
    services: dict[Annotated[str, Field(max_length=64)], Doing] = Field(max_length=30)
    requests: int = Field(ge=0)
    errors: int = Field(ge=0)


class State(_Strict):
    """How a server and the applications on it did lately. Compared, not kept (ADR-064)."""

    server: Doing
    apps: dict[Annotated[str, Field(max_length=16)], AppDoing] = Field(max_length=100)


class Greeting(_Strict):
    """Sent with every look for work."""

    version: str = Field(max_length=32)
    # name of the key that orders have to be signed with
    trusts: str = Field(pattern=r"^[0-9a-f]{16}$")
    # only when they changed, and once an hour
    facts: Facts | None = None
    # once a minute, when the agent has looked long enough
    state: State | None = None


class Order(BaseModel):
    body: str
    signatures: dict[str, str]


class Handover(BaseModel):
    """The next key of CloudPilot, signed with the one the server trusts now."""

    model_config = ConfigDict(from_attributes=True)

    public_key: str
    signature: str


class Question(BaseModel):
    """Something to read about one environment; it changes nothing, so nobody signs it."""

    id: UUID
    kind: Literal["LOGS", "METRICS"]
    question: dict[str, Any]


class Asked(BaseModel):
    questions: list[Question] = Field(default_factory=list)


class Next(Asked):
    handover: Handover | None = None  # to be followed before the order is read
    order: Order | None = None
    # when to ask again
    seconds: int


class Program(BaseModel):
    """The agent that is published now. The agent believes its signature, not this answer."""

    version: str
    folder: str


class StepReport(_Strict):
    step: Literal[
        "APPLY",
        "BUILD",
        "RELEASE",
        "ROLLOUT",
        "SERVERS",
        "HEALTH_CHECK",
        "DESTROY",
        "VERIFY_CLEAN",
    ]
    status: Literal["RUNNING", "SUCCESS", "FAILED", "SKIPPED"]
    message: Line | None = None
    log: list[Line] = Field(default_factory=list, max_length=100)


class Report(_Strict):
    steps: list[StepReport] = Field(default_factory=list, max_length=20)


class Thing(_Strict):
    type: str = Field(max_length=64)
    name: str = Field(max_length=255)
    id: str | None = Field(None, max_length=255)


class Outcome(_Strict):
    ok: bool
    code: str | None = Field(None, pattern=r"^[A-Z_]{1,64}$")
    message: Line | None = None
    resources: list[Thing] = Field(default_factory=list, max_length=100)
    # after destroying: what is still there, and what stays on purpose
    remaining: list[Line] = Field(default_factory=list, max_length=100)
    kept: list[Line] = Field(default_factory=list, max_length=100)


class Answer(_Strict):
    logs: Logs | None = None
    metrics: Metrics | None = None
    error: str = Field("", max_length=300)

    @model_validator(mode="after")
    def _one_of_them(self) -> Answer:
        if sum((self.logs is not None, self.metrics is not None, bool(self.error))) != 1:
            raise ValueError("an answer has logs, metrics or an error")
        return self
