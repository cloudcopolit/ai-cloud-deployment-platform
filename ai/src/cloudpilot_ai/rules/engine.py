"""Unified deterministic analysis engine combining CIR, 6 graphs, Matrix, AWS, and Cross-Layer."""

from __future__ import annotations

from dataclasses import dataclass

from cloudpilot_ai.analysis.facts import Facts
from cloudpilot_ai.analysis.snapshot import Snapshot
from cloudpilot_ai.aws import evaluate_aws_rules
from cloudpilot_ai.graphs import build_cir, build_communication_matrix, build_graphs
from cloudpilot_ai.intelligence.cache import ArtifactCache
from cloudpilot_ai.models.cir import CloudPilotIR
from cloudpilot_ai.models.communication import CommunicationMatrix
from cloudpilot_ai.models.findings import DiagnosticFinding
from cloudpilot_ai.models.graphs import ArchitectureGraphs
from cloudpilot_ai.rules.cross_layer import evaluate_cross_layer_rules


@dataclass
class DeterministicBundle:
    cir: CloudPilotIR
    graphs: ArchitectureGraphs
    matrix: CommunicationMatrix
    findings: list[DiagnosticFinding]


def run_deterministic_engine(
    snapshot: Snapshot,
    facts: Facts,
    *,
    sub_path: str | None = None,
    cache: ArtifactCache | None = None,
) -> DeterministicBundle:
    """Run deterministic normalization, graph construction, matrix, and all rule packs."""
    cir = build_cir(snapshot, facts, sub_path=sub_path, cache=cache)
    graphs = build_graphs(cir)
    matrix = build_communication_matrix(cir)
    findings = [
        *evaluate_cross_layer_rules(cir, matrix, facts, snapshot),
        *evaluate_aws_rules(cir, graphs),
    ]
    return DeterministicBundle(cir=cir, graphs=graphs, matrix=matrix, findings=findings)
