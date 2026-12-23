from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel


class TeamAuditEntry(BaseModel):
    id: UUID
    created_at: datetime
    action: str
    actor_user_id: UUID | None = None
    # empty: CloudPilot did it, following a plan or a rule somebody approved
    actor_name: str | None = None
    # the API token that acted for this person
    actor_token: str | None = None
    target_type: str
    target_id: str | None = None
    target_name: str | None = None  # of a person: whose role changed, who was removed
    plan_hash: str | None = None
    ip: str | None = None
    details: dict[str, Any] = {}
    entry_hash: str


class AuditPage(BaseModel):
    entries: list[TeamAuditEntry]
    # pass it as `before` to read on; empty at the end
    next: str | None = None


class AuditActions(BaseModel):
    actions: list[str]


class AuditVerification(BaseModel):
    """Every entry holds the hash of the one before it: a change or a gap shows."""

    intact: bool
    entries: int
    broken_entry_id: UUID | None = None
    checked_at: datetime
