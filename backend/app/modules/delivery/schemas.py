"""When new code goes to an environment by itself, and what may go without a person."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.integrations.code import Host

# always:       a person approves every plan (the default)
# new_versions: a plan that only replaces the code of what runs already needs nobody
# within_rules: also other changes, as long as they pass every rule and the budget, remove
#               nothing, and the code did not ask for new parts
Approval = Literal["always", "new_versions", "within_rules"]


class DeliveryRule(BaseModel):
    """Everything here is off until an admin turns it on for one environment."""

    model_config = ConfigDict(extra="forbid")

    on_push: bool = False
    branch: str | None = Field(None, min_length=1, max_length=255)
    # the repository's own tests and checks have to pass first
    wait_for_checks: bool = True
    required_checks: list[str] = Field(default_factory=list, max_length=20)  # empty: all of them
    approval: Approval = "always"
    # a release that does not answer its health check goes back to the one before
    undo_failed: bool = False
    show_in_repository: bool = True

    @field_validator("required_checks")
    @classmethod
    def _names(cls, names: list[str]) -> list[str]:
        cleaned = list(dict.fromkeys(name.strip() for name in names))
        if any(not name or len(name) > 200 for name in cleaned):
            raise ValueError("a check needs a name of at most 200 characters")
        return cleaned

    @model_validator(mode="after")
    def _has_a_branch(self) -> "DeliveryRule":
        if self.on_push and not self.branch:
            raise ValueError("choose the branch whose pushes are deployed")
        return self


class StoredRule(DeliveryRule):
    """The rule as the environment keeps it: a standing approval belongs to a person."""

    approved_by: UUID | None = None


class DeliveryCheck(BaseModel):
    name: str
    state: Literal["pending", "passed", "failed"]


class DeliveryRequest(BaseModel):
    """Which code to bring. Empty: the newest commit of the branch the environment follows."""

    model_config = ConfigDict(extra="forbid")

    # another commit of the same branch, e.g. the one a pipeline has just tested
    commit_sha: str | None = Field(None, pattern=r"^[0-9a-f]{40}$")


class DeliveryRead(BaseModel):
    """The way of one commit into the environment."""

    id: UUID
    environment_id: UUID
    status: str
    terminal: bool
    reason: str | None = None
    branch: str
    commit_sha: str
    commit_message: str
    checks: list[DeliveryCheck]
    # nobody asked for it: it followed a push
    automatic: bool
    analysis_id: UUID | None = None
    repository_id: UUID
    deployment_id: UUID | None = None
    deployment_status: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


class DeliveryOverview(BaseModel):
    rule: DeliveryRule
    # who gave the standing approval, while it is on
    approved_by: str | None = None
    # the repository and branches the live deployment came from; empty before the first one
    repository: str | None = None
    host: Host | None = None
    branches: list[str] = []
    # the host tells CloudPilot about pushes; otherwise CloudPilot looks every few minutes
    has_webhook: bool
    recent: list[DeliveryRead]


def stored(value: dict[str, Any] | None) -> StoredRule:
    return StoredRule.model_validate(value or {}, strict=False)
