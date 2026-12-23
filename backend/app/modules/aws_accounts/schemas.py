from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

REGION = r"^[a-z]{2}(-[a-z]+)+-\d$"


class AWSAccountConnectRequest(BaseModel):
    aws_account_id: str = Field(..., pattern=r"^\d{12}$")
    default_region: str = Field(default="us-east-1", pattern=REGION)
    client_id: UUID | None = None  # only this client's projects may run there


class AWSAccountUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: UUID | None  # null: every project of the team may use it


class AWSAccountRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    team_id: UUID
    client_id: UUID | None = None
    aws_account_id: str
    role_arn: str | None = None
    external_id: str
    default_region: str
    status: str
    connected_at: datetime
    last_verified_at: datetime | None = None
    state_bucket: str | None = None
    onboarding_stack: str | None = None
    verified_identity_arn: str | None = None
    external_id_enforced: bool | None = None
    verification_message: str | None = None
    onboarding_version: int | None = None


class OnboardingRead(BaseModel):
    """Everything the customer needs to deploy the onboarding stack. No secrets: the External ID
    is a shared identifier, not a credential."""

    stack_name: str
    region: str
    role_arn: str
    state_bucket: str
    boundary_arn: str
    external_id: str
    platform_principal_arn: str
    template: str
    cli_command: str
    # opens AWS with everything filled in; null until CloudPilot publishes its template
    quick_create_url: str | None = None


class EgressIpRead(BaseModel):
    ip: str
    cidr: str
    source: str
