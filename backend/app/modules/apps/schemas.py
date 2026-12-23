from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

AppScope = Literal["read", "propose"]


class Wish(BaseModel):
    """What an app put into the address it sent the person to (OAuth 2.1)."""

    model_config = ConfigDict(extra="forbid")

    response_type: str = Field("", max_length=20)
    client_id: str = Field(min_length=1, max_length=2000)
    redirect_uri: str = Field(min_length=1, max_length=1000)
    code_challenge: str = Field("", max_length=128)
    code_challenge_method: str = Field("", max_length=10)
    scope: str = Field("", max_length=200)
    state: str = Field("", max_length=2000)
    resource: str = Field("", max_length=500)


class AppTeam(BaseModel):
    id: UUID
    name: str
    apps: bool  # its members may connect apps
    may_allow: bool  # this person decides that


class WishRead(BaseModel):
    """What the page of consent shows."""

    name: str
    host: str | None  # whose page says that this is its name
    goes_to: str  # where the key goes
    scopes: list[AppScope]  # what it asked for
    teams: list[AppTeam]
    refused: str  # where a "no" leads


class Allow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    wish: Wish
    team_id: UUID
    scopes: list[AppScope] = Field(min_length=1, max_length=2)


class Allowed(BaseModel):
    address: str  # back to the app, with a code in it


class AppRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    host: str | None
    goes_to: str
    scopes: list[AppScope]
    user_id: UUID
    user_name: str | None = None
    created_at: datetime
    refreshed_at: datetime | None


class AppsRead(BaseModel):
    address: str  # what to give an app
    apps: list[AppRead]


class Registered(BaseModel):
    client_id: str
    client_name: str
    redirect_uris: list[str]
    token_endpoint_auth_method: Literal["none"] = "none"  # noqa: S105 - no secret at all
    grant_types: list[str] = ["authorization_code", "refresh_token"]
    response_types: list[str] = ["code"]


class Keys(BaseModel):
    access_token: str
    token_type: Literal["Bearer"] = "Bearer"  # noqa: S105
    expires_in: int
    refresh_token: str
    scope: str
