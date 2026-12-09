"""Normalized CloudPilot Intermediate Representation (CIR)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from cloudpilot_ai.contracts import ServiceType, Strict
from cloudpilot_ai.models.inventory import RepositoryInventory
from cloudpilot_ai.ontology import EpistemicStatus, PortCategory, ProtocolKind


class ApiEndpoint(Strict):
    service_id: str
    method: str = "ANY"
    path: str
    protocol: ProtocolKind = ProtocolKind.HTTP
    file_path: str
    line: int | None = Field(default=None, ge=1)
    source: str  # "openapi" | "fastapi" | "express" | "nest" | "spring" | "gin" | "grpc"


class EnvBinding(Strict):
    name: str
    component_id: str | None = None
    required: bool = True
    has_default: bool = False
    is_sensitive_name: bool = False
    referenced_in: list[str] = Field(default_factory=list)
    supplied_in: list[str] = Field(default_factory=list)


class NormalizedService(Strict):
    id: str
    name: str
    root: str
    service_type: ServiceType | None = None
    language: str | None = None
    framework: str | None = None
    static_site: bool = False
    needs_build: bool = False
    dockerfile: str | None = None
    docker_user: str | None = None
    docker_expose_ports: list[int] = Field(default_factory=list)
    compose_service: str | None = None
    compose_depends_on: list[str] = Field(default_factory=list)
    compose_host_ports: list[int] = Field(default_factory=list)
    compose_container_ports: list[int] = Field(default_factory=list)
    k8s_workload: str | None = None
    k8s_container_ports: list[int] = Field(default_factory=list)
    listener_port: int | None = None
    listener_port_category: PortCategory = PortCategory.UNKNOWN
    listener_epistemic: EpistemicStatus = EpistemicStatus.UNCERTAIN
    health_endpoints: list[str] = Field(default_factory=list)
    internal_deps: list[str] = Field(default_factory=list)
    external_urls: list[str] = Field(default_factory=list)
    data_store_refs: list[str] = Field(default_factory=list)


class IaCResource(Strict):
    id: str  # canonical e.g. "tf:aws_lb.this" or "cfn:DeployRole" or "k8s:Deployment/api"
    provider: Literal["aws", "kubernetes", "docker", "other"] = "aws"
    iac_source: Literal["terraform", "cloudformation", "cdk", "kubernetes", "helm", "compose"]
    resource_type: str
    logical_name: str
    file_path: str
    line_start: int | None = Field(default=None, ge=1)
    line_end: int | None = Field(default=None, ge=1)
    attributes: dict[str, Any] = Field(default_factory=dict)
    references: list[str] = Field(default_factory=list)
    depends_on: list[str] = Field(default_factory=list)


class CloudPilotIR(Strict):
    repo_name: str
    sub_path: str | None = None
    inventory: RepositoryInventory
    services: list[NormalizedService] = Field(default_factory=list)
    endpoints: list[ApiEndpoint] = Field(default_factory=list)
    env_bindings: list[EnvBinding] = Field(default_factory=list)
    iac_resources: list[IaCResource] = Field(default_factory=list)
    unresolved_indirections: list[dict[str, str]] = Field(default_factory=list)
