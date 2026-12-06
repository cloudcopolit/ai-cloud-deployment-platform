"""Phase 8 unified evidence-grounded finding schema."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import Field

from cloudpilot_ai.contracts import Strict
from cloudpilot_ai.ontology import EpistemicStatus


class DiagnosticSeverity(StrEnum):
    BLOCKER = "BLOCKER"
    HIGH = "HIGH"
    WARNING = "WARNING"
    INFO = "INFO"


FindingCategory = Literal[
    "architecture",
    "networking",
    "iam_security",
    "reliability",
    "cost",
    "compatibility",
    "communication",
    "configuration",
    "secret",
    "readiness",
]

AnalysisMethod = Literal[
    "deterministic_rule",
    "graph_analysis",
    "external_tool",
    "selective_llm",
]


class SourceLocation(Strict):
    file_path: str
    line_start: int | None = Field(default=None, ge=1)
    line_end: int | None = Field(default=None, ge=1)
    resource_type: str | None = None
    resource_id: str | None = None
    attribute_path: str | None = None
    content_sha256: str | None = None


class ClaimRecord(Strict):
    """One side of a detected conflict or supporting evidence."""

    source: str
    value: str
    location: SourceLocation | None = None
    epistemic_status: EpistemicStatus = EpistemicStatus.FACT_DIRECT


class DiagnosticFinding(Strict):
    finding_id: str
    rule_id: str
    title: str
    category: FindingCategory
    severity: DiagnosticSeverity
    description: str
    affected_components: list[str] = Field(default_factory=list)
    locations: list[SourceLocation] = Field(default_factory=list)
    supporting_evidence: list[str] = Field(default_factory=list)
    analysis_method: AnalysisMethod
    verification_status: EpistemicStatus
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    conflicting_claims: list[ClaimRecord] = Field(default_factory=list)
    remediation: str | None = None
    limitations: str = (
        "Static repository analysis only; runtime reachability and live cloud state "
        "are not verified without execution."
    )


class ComprehensiveReport(Strict):
    """Full research & engineering diagnostic output alongside v1.1 AnalysisReport."""

    schema_version: str = "2.0"
    findings: list[DiagnosticFinding] = Field(default_factory=list)
    unverified_findings: list[DiagnosticFinding] = Field(default_factory=list)
    tool_executions: list[dict[str, Any]] = Field(default_factory=list)
    telemetry: dict[str, Any] = Field(default_factory=dict)
