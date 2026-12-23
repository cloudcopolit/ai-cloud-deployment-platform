from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, IPvAnyAddress, field_validator

from app.servers.facts import Facts


class ServerCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=60)
    client_id: UUID | None = None  # only this client's projects may run there

    @field_validator("name")
    @classmethod
    def _trimmed(cls, value: str) -> str:
        if not (name := value.strip()):
            raise ValueError("Give the server a name.")
        return name


class ServerUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(None, min_length=1, max_length=60)
    # where people reach it, when that is not the address its requests come from
    address: IPvAnyAddress | None = None
    # where the other servers of the team reach it, for example in a private network
    inner_address: IPvAnyAddress | None = None
    client_id: UUID | None = None


class ServerEnvironment(BaseModel):
    id: UUID
    name: str
    project_id: UUID
    project_name: str
    main: bool  # false: it runs copies for another server


class ServerRead(BaseModel):
    id: UUID
    name: str
    client_id: UUID | None
    status: Literal["PENDING", "ACTIVE", "REVOKED"]
    online: bool
    last_seen_at: datetime | None
    agent_version: str | None
    newer_agent: str | None  # the version somebody could update to
    address: str | None
    # its address can be reached from the internet, as far as the number tells
    public: bool
    inner_address: str | None
    facts: Facts | None
    # what stands in the way of deploying here
    problems: list[str]
    environments: list[ServerEnvironment]
    created_at: datetime


class InstallCommand(BaseModel):
    """Shown once. The key in it works once, for a short time."""

    server: ServerRead
    command: str
    # when the agent is not published: how to do the same with a file you built
    by_hand: str
    expires_at: datetime
