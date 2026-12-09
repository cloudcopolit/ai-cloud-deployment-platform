"""Phase 3 port bindings and communication matrix models."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from cloudpilot_ai.contracts import Strict
from cloudpilot_ai.ontology import EpistemicStatus, PortCategory, ProtocolKind


class PortBinding(Strict):
    component_id: str
    port: int = Field(ge=1, le=65535)
    protocol: ProtocolKind = ProtocolKind.UNKNOWN
    category: PortCategory
    host_binding: str | None = None  # e.g. "0.0.0.0", "127.0.0.1", "10.0.0.0/8"
    file_path: str
    line: int | None = Field(default=None, ge=1)
    epistemic_status: EpistemicStatus = EpistemicStatus.FACT_DIRECT


class CommunicationEdge(Strict):
    source_service: str
    destination_service: str
    protocol: ProtocolKind = ProtocolKind.UNKNOWN
    port: int | None = Field(default=None, ge=1, le=65535)
    direction: Literal["ingress", "east_west", "egress"] = "east_west"
    config_source: str
    evidence_location: str
    expected_reachability: Literal[
        "reachable_static",
        "blocked_static",
        "publicly_exposed",
        "internal_only",
        "unknown",
    ] = "unknown"
    security_restrictions: list[str] = Field(default_factory=list)
    validation_status: EpistemicStatus = EpistemicStatus.REQUIRES_RUNTIME_VALIDATION
    potential_misconfiguration: str | None = None


class CommunicationMatrix(Strict):
    port_bindings: list[PortBinding] = Field(default_factory=list)
    edges: list[CommunicationEdge] = Field(default_factory=list)
