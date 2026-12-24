from datetime import datetime
from typing import Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator

from app.modules.environments.settings import EnvironmentSettings, ServiceSize, Size
from app.modules.environments.suggestions import KnownValue, problem_with
from app.modules.previews.schemas import PullRequest

ENVIRONMENT_NAME = r"^[a-z][a-z0-9-]{0,18}[a-z0-9]$"
VARIABLE_NAME = r"^[A-Za-z_][A-Za-z0-9_]{0,127}$"
DOMAIN_NAME = r"^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$"
# Set by the deployment itself; a customer value would silently break the application.
RESERVED_VARIABLES = frozenset({"PORT"})


class EnvironmentCreateRequest(BaseModel):
    name: str = Field(..., pattern=ENVIRONMENT_NAME)
    size: Size = "development"
    # where it runs: an AWS account or a server of the team, now or later
    aws_account_id: UUID | None = None
    server_id: UUID | None = None
    settings: dict[str, Any] = Field(default_factory=dict)
    # private, and open to the address this request comes from
    only_from_here: bool = False


class EnvironmentUpdateRequest(BaseModel):
    aws_account_id: UUID | None = None
    server_id: UUID | None = None
    # all other servers that run copies too; an empty list: only the main one
    other_server_ids: list[UUID] | None = Field(None, max_length=10)
    settings: dict[str, Any] | None = None
    protected: bool | None = None
    # only admins and people named for it see variables and logs
    restricted: bool | None = None
    # whoever asks for a deployment may not approve it
    four_eyes: bool | None = None
    # approving and destroying take somebody who signed in with a second factor
    second_factor: bool | None = None
    # the assistant may read the log lines of this environment
    assistant_logs: bool | None = None


class EstimateRequest(BaseModel):
    settings: dict[str, Any] = Field(default_factory=dict)


class EstimateLine(BaseModel):
    part: str
    monthly_usd: float
    basis: str


class ServiceEstimate(BaseModel):
    """A service of the project and the size it gets in this environment."""

    name: str
    worker: bool
    size: ServiceSize


class EstimateRead(BaseModel):
    """Before any plan: the plan of a deployment prices what OpenTofu will really create. On a
    server nothing is paid to AWS; there the memory is what runs out."""

    region: str | None
    memory_mb: int | None = None
    database: str | None
    cache: bool
    site: bool
    services: list[ServiceEstimate]
    monthly_usd: float
    shares_with: str | None = None  # whose network it lives in, or would
    lines: list[EstimateLine]
    pricing_as_of: str | None


class SizeRead(BaseModel):
    size: Size
    settings: EnvironmentSettings
    monthly_usd: float


class OtherServer(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str


class EnvironmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    aws_account_id: UUID | None = None
    server_id: UUID | None = None
    # where it answers on the server while it has no domain
    server_port: int | None = None
    # servers next to it that run copies as well, and the port where they call the main one
    other_servers: list[OtherServer] = []
    bridge_port: int | None = None
    name: str
    size: Size
    settings: EnvironmentSettings
    protected: bool
    restricted: bool
    four_eyes: bool
    second_factor: bool
    assistant_logs: bool
    # OFF: outside of its working hours, stopped until they begin
    power: Literal["ON", "STOPPING", "OFF", "STARTING"] = "ON"
    # the copy for a pull request: of which environment, for which one, and until when
    preview_of_id: UUID | None = None
    preview: PullRequest | None = None
    expires_at: datetime | None = None
    # what the reader may do here
    permissions: list[str]
    created_at: datetime
    updated_at: datetime
    # settings that reach AWS with the next deployment
    pending_settings: list[str] = []
    # things that are wrong right now
    open_alerts: int = 0
    # destroy is possible, and needed before the environment can be removed
    has_infrastructure: bool = False
    # what runs there now
    url: str | None = None
    # services with an address of their own next to it
    addresses: dict[str, str] = {}
    # environments that share a network: whose it lives in, and who lives in its own
    lives_with: str | None = None
    guests: list[str] = []
    live_deployment_id: UUID | None = None
    latest_deployment_id: UUID | None = None
    latest_deployment_status: str | None = None


class DetachRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=64)  # typed by the person, as for destroying


class DetachedRead(BaseModel):
    """An environment that goes on without CloudPilot, and where its owner finds its parts."""

    id: UUID
    name: str
    detached_at: datetime | None
    kept: list[str]


class AttachedRead(BaseModel):
    id: UUID


# ───────────────────────── variables ─────────────────────────
class VariableWrite(BaseModel):
    name: str = Field(..., pattern=VARIABLE_NAME)
    kind: Literal["plain", "secret"]
    # SecretStr for both kinds: a value never shows up in logs or validation errors
    value: SecretStr | None = Field(None, max_length=16_384)
    # instead of a value: CloudPilot makes up a long random one, which nobody gets to see
    generate: bool = False

    @field_validator("name")
    @classmethod
    def _not_reserved(cls, value: str) -> str:
        if value in RESERVED_VARIABLES:
            raise ValueError(f"{value} is set by CloudPilot.")
        return value

    @model_validator(mode="after")
    def _one_source(self) -> Self:
        if self.generate == (self.value is not None):
            raise ValueError("Give a value, or let CloudPilot make one up.")
        if self.generate and self.kind != "secret":
            raise ValueError("Only a secret can be made up.")
        plain = self.value.get_secret_value() if self.kind == "plain" and self.value else ""
        if problem := problem_with(plain):
            raise ValueError(problem)
        return self


class VariablesUpdateRequest(BaseModel):
    set: list[VariableWrite] = Field(default_factory=list, max_length=200)
    remove: list[str] = Field(default_factory=list, max_length=200)

    @field_validator("set")
    @classmethod
    def _once(cls, values: list[VariableWrite]) -> list[VariableWrite]:
        if len({v.name for v in values}) != len(values):
            raise ValueError("Each variable can appear once.")
        return values


class VariableRead(BaseModel):
    """A secret shows its name and when it changed, never its value."""

    model_config = ConfigDict(from_attributes=True)

    name: str
    kind: Literal["plain", "secret"]
    plain_value: str | None = None
    updated_at: datetime


class VariablesRead(BaseModel):
    variables: list[VariableRead]
    # names the analyzed code reads that have no value here yet
    missing: list[str]
    # names it reads as well, and has a value of its own for
    optional: list[str] = Field(default_factory=list)
    # what CloudPilot can fill in for names of both lists
    suggested: dict[str, KnownValue] = Field(default_factory=dict)
    # the running release was made with older values: deploy to apply the change
    pending: bool


# ───────────────────────── domain ─────────────────────────
class DomainRequest(BaseModel):
    name: str = Field(..., pattern=DOMAIN_NAME, max_length=253)

    @field_validator("name", mode="before")
    @classmethod
    def _lowercase(cls, value: object) -> object:
        return value.strip().lower().rstrip(".") if isinstance(value, str) else value


class DnsRecord(BaseModel):
    purpose: Literal["certificate", "traffic"]
    name: str
    type: Literal["CNAME", "A", "AAAA"] = "CNAME"
    value: str


class DomainRead(BaseModel):
    name: str
    status: Literal["PENDING_VALIDATION", "ISSUED", "FAILED"]
    records: list[DnsRecord]
