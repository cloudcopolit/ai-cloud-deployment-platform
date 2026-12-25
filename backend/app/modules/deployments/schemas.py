from datetime import datetime
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.actors import Actor

# whether the reader can decide about a plan; "second_person": they asked for it themselves, and
# this environment wants somebody else
YourDecision = Literal["allowed", "second_person", "second_factor", "not_allowed"]
IMAGE_DIGEST = r"^[a-z0-9][a-z0-9._/:-]{0,250}@sha256:[0-9a-f]{64}$"


# ───────────────────────── requests ─────────────────────────
class RepositorySource(BaseModel):
    """Build the analyzed commit in the customer's account; an image that exists is reused."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["repository"] = "repository"


class ImageSource(BaseModel):
    """An image that is already in the registry of the environment's AWS account."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["image"]
    image_uri: str = Field(..., max_length=300, pattern=IMAGE_DIGEST)


class DeploymentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    architecture_version_id: UUID
    # a newer commit in the same design; without it, the commit the design was made from
    analysis_id: UUID | None = None
    source: Annotated[RepositorySource | ImageSource, Field(discriminator="type")] = Field(
        default_factory=RepositorySource
    )
    # a person looked at the list of missing variables and decided to go on
    allow_missing_variables: bool = False


class PromoteDeploymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    allow_missing_variables: bool = False


class RollbackDeploymentRequest(BaseModel):
    """Without a target: the release before the one that answers visitors now."""

    model_config = ConfigDict(extra="forbid")

    target_deployment_id: UUID | None = None


class ApprovalDecisionRequest(BaseModel):
    """A rejection needs a reason in the person's own words: it is read later, and by others."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    decision: Literal["APPROVED", "REJECTED"]
    plan_hash: str = Field(..., pattern=r"^[0-9a-f]{64}$")
    reason: str | None = Field(None, max_length=500)

    @model_validator(mode="after")
    def _says_why(self) -> Self:
        if self.decision == "REJECTED" and len(self.reason or "") < 3:
            raise ValueError("Write why you reject this plan.")
        return self


class DestroyRequest(BaseModel):
    # the environment's name, typed by the person who destroys it
    confirm: str = Field(..., max_length=20)


# ───────────────────────── responses ─────────────────────────
class DeploymentStepRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    step_type: str
    step_order: int
    status: str
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error_code: str | None = None
    error_message: str | None = None
    output_data: dict | None = None


class ApprovalRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    deployment_id: UUID | None = None
    requested_by: UUID
    approved_by: UUID | None = None
    # who decided, for people
    by: Actor | None = None
    status: str
    reason: str | None = None
    requested_at: datetime
    decided_at: datetime | None = None
    plan_hash: str | None = None
    expires_at: datetime | None = None
    consumed_at: datetime | None = None


class InfrastructureResourceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    resource_type: str
    resource_name: str
    aws_resource_id: str | None = None
    aws_arn: str | None = None
    region: str
    status: str


class AuditEntryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    created_at: datetime
    action: str
    actor_user_id: UUID | None = None
    actor: Actor | None = None
    target_type: str
    target_id: str | None = None
    plan_hash: str | None = None
    ip: str | None = None
    details: dict[str, Any] = {}
    entry_hash: str


class DeploymentEnvironment(BaseModel):
    id: UUID
    name: str
    size: Literal["development", "staging", "production"]


class DeploymentSummary(BaseModel):
    """One row of a list."""

    id: UUID
    project_id: UUID
    environment: DeploymentEnvironment
    status: str
    terminal: bool
    # release: new version; promotion: from another environment; rollback: an earlier release
    kind: Literal["release", "promotion", "rollback"]
    commit_sha: str
    created_at: datetime
    completed_at: datetime | None = None
    created_by: UUID | None = None
    requested_by: Actor
    monthly_cost_usd: float | None = None
    error_code: str | None = None
    error_message: str | None = None


class DeployedService(BaseModel):
    """A container of this release. Without a path it is a worker, or only for other services."""

    name: str
    image_uri: str | None = None  # None until it is built
    path: str | None = None
    command: str | None = None
    release_command: str | None = None
    cpu: int
    memory: int
    min_tasks: int
    max_tasks: int


class KnownProblem(BaseModel):
    code: str
    message: str
    suggested_action: str | None = None


class DeploymentRead(DeploymentSummary):
    repository_id: UUID
    commit_id: UUID
    architecture_version_id: UUID
    # where that design is read
    architecture_id: UUID
    architecture_version: int
    # the analysis of the deployed commit; its design may come from an older one
    analysis_id: UUID
    # one of the two
    aws_account_id: UUID | None = None
    server_id: UUID | None = None
    server_name: str | None = None
    promoted_from_id: UUID | None = None
    rolled_back_from_id: UUID | None = None
    rollback_target_id: UUID | None = None
    trigger_type: str
    # somebody cancelled; what runs stops within seconds
    cancel_requested: bool = False
    started_at: datetime | None = None
    # built by CloudPilot; otherwise the customer named an image of their own
    from_repository: bool
    services: list[DeployedService] = []
    # folder of the static files this release shows
    site: str | None = None
    region: str | None = None
    access: Literal["private", "public"]
    allowed_cidrs: list[str] = []
    domain: str | None = None
    monthly_budget_usd: float | None = None
    plan_hash: str | None = None
    plan_summary: dict | None = None
    cost_estimate: dict | None = None
    policy_results: list | None = None
    outputs: dict | None = None
    health: dict | None = None
    destroy_check: dict | None = None
    sessions: list = []
    # address of the application while this release is the one that answers
    url: str | None = None
    addresses: dict[str, str] = {}  # of the services that have one of their own
    steps: list[DeploymentStepRead] = []
    approval: ApprovalRead | None = None
    resources: list[InfrastructureResourceRead] = []
    # what the analysis found in this commit that will stop it from working where it runs
    known_problems: list[KnownProblem] = []
    # what the reader may do here, and whether something is left out for them
    permissions: list[str] = []
    your_decision: YourDecision | None = None  # while the plan waits
    details_hidden: bool = False
