import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class WaysIn(BaseModel):
    """Who can tell this installation who somebody is."""

    github: bool = True
    gitlab: bool
    google: bool


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105 - OAuth token type label, not a secret


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    github_user_id: str
    name: str | None
    email: str | None
    avatar_url: str | None


class SupportGuest(BaseModel):
    """Somebody of CloudPilot's staff who looks at one team's pages."""

    name: str
    team_id: uuid.UUID
    until: datetime


class Me(UserRead):
    support: SupportGuest | None = None


class DevLoginRequest(BaseModel):
    github_user_id: str


class EmailLoginRequest(BaseModel):
    email: str
    name: str | None = None
