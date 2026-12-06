from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class WorkloadProfileInput(BaseModel):
    expected_users: int = Field(default=1000, ge=1)
    peak_to_avg_ratio: float = Field(default=3.0, ge=1.0, le=100.0)
    region: str = Field(default="us-east-1", max_length=32)
    monthly_data_growth_gb: float = Field(default=5.0, ge=0.0)
    availability_target: float = Field(default=99.9, ge=90.0, le=99.999)
    avg_requests_per_user_per_day: int = Field(default=10, ge=1)


class ArchitectureGenerateRequest(BaseModel):
    region: str = Field(default="us-east-1", max_length=32)
    name: str | None = Field(default=None, max_length=255)
    workload_profile: WorkloadProfileInput | None = None
    allow_blocked: bool = False


class ArchitectureClarifyRequest(BaseModel):
    conversation_history: list[str] = Field(default_factory=list)


class ArchitectureClarifyResponse(BaseModel):
    status: Literal["ready", "clarification_needed"]
    workload_profile: dict[str, Any] | None = None
    questions: list[str] = Field(default_factory=list)
    inferred_partial: dict[str, Any] = Field(default_factory=dict)


class ArchitectureEditRequest(BaseModel):
    chat_message: str | None = None
    canvas_events: list[dict[str, Any]] = Field(default_factory=list)
    use_sam: bool = False
    format: Literal["cloudformation", "sam", "terraform", "ansible"] = "cloudformation"
    network_mode: Literal["managed", "external"] = "managed"


class ArchitectureVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    architecture_id: UUID
    version_number: int
    source_analysis_id: UUID | None = None
    status: str
    architecture_data: dict
    created_by: UUID | None = None
    created_at: datetime
    monthly_cost: float = 0.0


class ArchitectureEditResponse(BaseModel):
    version: ArchitectureVersionRead
    applied_ops: list[dict[str, Any]] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    diff_summary: list[str] = Field(default_factory=list)
    template_yaml: str
    validation: dict[str, Any]
    deploy_commands: list[str] = Field(default_factory=list)


class ArchitectureTemplateResponse(BaseModel):
    format: str
    stack_name: str
    region: str
    network_mode: str
    template_yaml: str
    validation: dict[str, Any]
    deploy_commands: list[str] = Field(default_factory=list)


class ArchitectureRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    name: str
    status: str
    created_at: datetime
    updated_at: datetime
    versions_count: int = 0
    latest_version: ArchitectureVersionRead | None = None
