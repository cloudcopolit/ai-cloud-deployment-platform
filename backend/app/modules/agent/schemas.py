"""What agents and CloudPilot say to each other. The same shapes are in go/internal/agent."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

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


class Greeting(_Strict):
    """Sent with every look for work."""

    version: str = Field(max_length=32)
    # only when they changed, and once an hour
    facts: Facts | None = None


class Order(BaseModel):
    body: str
    signature: str


class Next(BaseModel):
    order: Order | None = None
    # when to ask again
    seconds: int


class StepReport(_Strict):
    step: Literal["APPLY", "BUILD", "RELEASE", "ROLLOUT", "HEALTH_CHECK", "DESTROY", "VERIFY_CLEAN"]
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
