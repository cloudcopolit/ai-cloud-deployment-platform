from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

Scope = Literal["read", "deploy", "variables", "approve"]


class TokenCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=60)
    # read is always included; approving with a token is a decision of its own
    scopes: list[Scope] = Field(default=["read"], max_length=4)
    expires_in_days: int = Field(90, ge=1, le=365)

    @field_validator("scopes")
    @classmethod
    def _ordered(cls, scopes: list[str]) -> list[str]:
        return sorted({"read", *scopes})


class TokenRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    prefix: str
    scopes: list[str]
    user_id: UUID
    user_name: str | None = None
    created_at: datetime
    expires_at: datetime
    last_used_at: datetime | None = None


class TokenCreated(TokenRead):
    token: str  # shown once
