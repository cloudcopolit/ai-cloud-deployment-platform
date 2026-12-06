"""Phase 2 six-view multi-graph models with JSON and Mermaid export."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import Field

from cloudpilot_ai.contracts import Strict
from cloudpilot_ai.ontology import EpistemicStatus


class GraphLayer(StrEnum):
    SOURCE_DEPENDENCY = "source_dependency"
    RUNTIME_COMMUNICATION = "runtime_communication"
    DEPLOYMENT_DEPENDENCY = "deployment_dependency"
    NETWORK_CONNECTIVITY = "network_connectivity"
    CLOUD_INFRASTRUCTURE = "cloud_infrastructure"
    SECURITY_TRUST_BOUNDARY = "security_trust_boundary"


class GraphNode(Strict):
    id: str
    label: str
    kind: str
    layer: GraphLayer
    trust_zone: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class GraphEdge(Strict):
    source: str
    target: str
    relationship_type: str
    evidence_source: str
    evidence_location: str
    epistemic_status: EpistemicStatus
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    statically_established: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)


class TypedGraph(Strict):
    layer: GraphLayer
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)
    anomalies: list[str] = Field(default_factory=list)

    def to_mermaid(self) -> str:
        lines = ["flowchart LR"]
        seen_ids: dict[str, str] = {}
        for idx, node in enumerate(self.nodes):
            safe = f"n{idx}"
            seen_ids[node.id] = safe
            clean_label = node.label.replace('"', "'")
            lines.append(f'    {safe}["{clean_label} ({node.kind})"]')
        for edge in self.edges:
            s = seen_ids.get(edge.source)
            t = seen_ids.get(edge.target)
            if s and t:
                rel = edge.relationship_type.replace('"', "'")
                lines.append(f'    {s} -->|"{rel}"| {t}')
        return "\n".join(lines)


class ArchitectureGraphs(Strict):
    source_dependency: TypedGraph = Field(
        default_factory=lambda: TypedGraph(layer=GraphLayer.SOURCE_DEPENDENCY)
    )
    runtime_communication: TypedGraph = Field(
        default_factory=lambda: TypedGraph(layer=GraphLayer.RUNTIME_COMMUNICATION)
    )
    deployment_dependency: TypedGraph = Field(
        default_factory=lambda: TypedGraph(layer=GraphLayer.DEPLOYMENT_DEPENDENCY)
    )
    network_connectivity: TypedGraph = Field(
        default_factory=lambda: TypedGraph(layer=GraphLayer.NETWORK_CONNECTIVITY)
    )
    cloud_infrastructure: TypedGraph = Field(
        default_factory=lambda: TypedGraph(layer=GraphLayer.CLOUD_INFRASTRUCTURE)
    )
    security_trust_boundary: TypedGraph = Field(
        default_factory=lambda: TypedGraph(layer=GraphLayer.SECURITY_TRUST_BOUNDARY)
    )

    def all_graphs(self) -> list[TypedGraph]:
        return [
            self.source_dependency,
            self.runtime_communication,
            self.deployment_dependency,
            self.network_connectivity,
            self.cloud_infrastructure,
            self.security_trust_boundary,
        ]
