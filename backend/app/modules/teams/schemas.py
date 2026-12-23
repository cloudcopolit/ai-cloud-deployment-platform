from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.permissions import TeamRole
from app.models.team_member import CLIENT_ROLES
from app.modules.billing.schemas import InvoiceSummary

GITHUB_LOGIN = r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$"
EMAIL = r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$"


class TeamMemberRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: UUID
    name: str | None = None
    email: str | None = None
    avatar_url: str | None = None
    role: str
    client_id: UUID | None = None  # they see only this client's projects
    joined_at: datetime
    # at their last sign-in; None: not known, or not for you to know
    second_factor: bool | None = None


class ClientName(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str


class TeamRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    role: str
    # the reader was invited to one client, and sees only its projects
    client: ClientName | None = None
    # what the reader may do in all of it; a project or an environment can differ
    permissions: list[str] = []
    created_at: datetime
    member_count: int = 1
    project_count: int = 0
    plan_code: str = "FREE"
    # members may ask the assistant
    assistant: bool = False
    apps: bool = False  # members may connect apps of others
    # why CloudPilot stopped new work of this team; None: it did not
    paused_reason: str | None = None
    unpaid: bool = False  # and the reason is an invoice


class TeamCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)


class TeamUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(None, min_length=1, max_length=255)
    # whether members may ask the assistant, and connect apps of others
    assistant: bool | None = None
    apps: bool | None = None


class MemberUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: TeamRole


# ───────────────────────── exceptions to the role ─────────────────────────
class ExceptionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    project_id: UUID
    environment_id: UUID | None = None  # without one: the whole project
    role: TeamRole

    @field_validator("role")
    @classmethod
    def _no_owner_of_a_part(cls, role: str) -> str:
        if role == "OWNER":
            raise ValueError("a team has owners, a project has none")
        return role


class ExceptionRead(BaseModel):
    id: UUID
    user_id: UUID
    user_name: str | None = None
    project_id: UUID
    project_name: str
    environment_id: UUID | None = None
    environment_name: str | None = None
    role: str
    created_at: datetime


# ───────────────────────── invitations ─────────────────────────
class InvitationCreate(BaseModel):
    """For one person, named by email address or GitHub login."""

    model_config = ConfigDict(extra="forbid")

    email: str | None = Field(None, max_length=320, pattern=EMAIL)
    github_login: str | None = Field(None, pattern=GITHUB_LOGIN)
    role: TeamRole = "DEVELOPER"
    client_id: UUID | None = None  # only this client's projects, and nothing of the team

    @field_validator("email", "github_login", mode="before")
    @classmethod
    def _plain(cls, value: object) -> object:
        return value.strip().removeprefix("@").lower() if isinstance(value, str) else value

    @model_validator(mode="after")
    def _one_person(self) -> Self:
        if (self.email is None) == (self.github_login is None):
            raise ValueError("give an email address or a GitHub login")
        if self.client_id is not None and self.role not in CLIENT_ROLES:
            raise ValueError("somebody of one client can be a developer, approver or viewer")
        return self


class InvitationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str | None = None
    github_login: str | None = None
    role: str
    client_id: UUID | None = None
    created_at: datetime
    expires_at: datetime


class InvitationCreated(InvitationRead):
    link: str  # shown once


class InvitationKey(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(..., max_length=100)


class InvitationPreview(BaseModel):
    team_name: str
    invited_by: str | None = None
    role: str
    client: str | None = None  # only the projects of this client
    person: str
    is_you: bool


class JoinedTeam(BaseModel):
    team_id: UUID


# ───────────────────────── the end ─────────────────────────
class StillThere(BaseModel):
    """An environment that has to be destroyed or detached before the team can end."""

    project_id: UUID
    project: str
    environment_id: UUID
    environment: str
    moving: bool  # a deployment is on its way


class ClosingRead(BaseModel):
    still_there: list[StillThere]
    open_invoices: list[InvoiceSummary]
    servers: list[str]
    aws_accounts: list[str]


class TeamClose(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=255)  # typed by the person


class Closed(BaseModel):
    closed: bool
    # the last invoice, to be paid first
    invoice_id: UUID | None = None
