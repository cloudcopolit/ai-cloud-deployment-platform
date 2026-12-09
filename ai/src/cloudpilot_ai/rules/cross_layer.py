"""Cross-layer deterministic rules spanning application code, containers, and cloud IaC."""

from __future__ import annotations

import hashlib
from collections import Counter

from cloudpilot_ai.analysis.ambiguity import EXCERPT_CHARS, evidenced_ports
from cloudpilot_ai.analysis.facts import Facts
from cloudpilot_ai.analysis.snapshot import Snapshot
from cloudpilot_ai.models.cir import CloudPilotIR
from cloudpilot_ai.models.communication import CommunicationMatrix
from cloudpilot_ai.models.findings import (
    ClaimRecord,
    DiagnosticFinding,
    DiagnosticSeverity,
    SourceLocation,
)
from cloudpilot_ai.ontology import EpistemicStatus


def _fid(rule_id: str, *parts: str) -> str:
    digest = hashlib.sha256(":".join((rule_id, *parts)).encode("utf-8")).hexdigest()[:10]
    return f"{rule_id}-{digest}"


def evaluate_cross_layer_rules(
    cir: CloudPilotIR,
    matrix: CommunicationMatrix,
    facts: Facts,
    snapshot: Snapshot,
) -> list[DiagnosticFinding]:
    """Detect cross-artifact port, healthcheck, env, root-user, and conflict defects."""
    findings: list[DiagnosticFinding] = []

    # CP-XLAYER-001: Service listener port vs Dockerfile EXPOSE vs Compose/K8s container target
    for svc in cir.services:
        if svc.static_site or svc.listener_port is None:
            continue
        if svc.docker_expose_ports and svc.listener_port not in svc.docker_expose_ports:
            findings.append(
                DiagnosticFinding(
                    finding_id=_fid("CP-XLAYER-001", svc.id, "dockerfile"),
                    rule_id="CP-XLAYER-001",
                    title="Application port disagrees with Dockerfile EXPOSE",
                    category="communication",
                    severity=DiagnosticSeverity.WARNING,
                    description=(
                        f"Service '{svc.name}' listens on {svc.listener_port}, but "
                        f"{svc.dockerfile} exposes {svc.docker_expose_ports}."
                    ),
                    affected_components=[svc.id],
                    locations=[SourceLocation(file_path=svc.dockerfile or svc.root)],
                    analysis_method="deterministic_rule",
                    verification_status=EpistemicStatus.CONFLICTING,
                    conflicting_claims=[
                        ClaimRecord(
                            source="application_listener",
                            value=str(svc.listener_port),
                            epistemic_status=svc.listener_epistemic,
                        ),
                        ClaimRecord(
                            source=svc.dockerfile or "Dockerfile",
                            value=str(svc.docker_expose_ports),
                            epistemic_status=EpistemicStatus.FACT_DIRECT,
                        ),
                    ],
                    remediation="Align Dockerfile EXPOSE and application listening port.",
                )
            )
        if svc.compose_container_ports and svc.listener_port not in svc.compose_container_ports:
            findings.append(
                DiagnosticFinding(
                    finding_id=_fid("CP-XLAYER-001", svc.id, "compose"),
                    rule_id="CP-XLAYER-001",
                    title="Application port disagrees with Compose container target port",
                    category="communication",
                    severity=DiagnosticSeverity.HIGH,
                    description=(
                        f"Service '{svc.name}' listens on {svc.listener_port}, but Compose maps "
                        f"container port(s) {svc.compose_container_ports}."
                    ),
                    affected_components=[svc.id],
                    locations=[SourceLocation(file_path="docker-compose")],
                    analysis_method="deterministic_rule",
                    verification_status=EpistemicStatus.CONFLICTING,
                    remediation=(
                        "Update Compose target port or service PORT configuration to match."
                    ),
                )
            )
        if svc.k8s_container_ports and svc.listener_port not in svc.k8s_container_ports:
            findings.append(
                DiagnosticFinding(
                    finding_id=_fid("CP-XLAYER-001", svc.id, "k8s"),
                    rule_id="CP-XLAYER-001",
                    title="Application port disagrees with Kubernetes containerPort",
                    category="communication",
                    severity=DiagnosticSeverity.HIGH,
                    description=(
                        f"Service '{svc.name}' listens on {svc.listener_port}, but Kubernetes "
                        f"workload {svc.k8s_workload} declares containerPort "
                        f"{svc.k8s_container_ports}."
                    ),
                    affected_components=[svc.id, svc.k8s_workload or "k8s"],
                    locations=[SourceLocation(file_path=svc.root)],
                    analysis_method="deterministic_rule",
                    verification_status=EpistemicStatus.CONFLICTING,
                    remediation=(
                        "Ensure Kubernetes containerPort matches the application listener port."
                    ),
                )
            )

    # CP-XLAYER-002: ALB Target Group health_check_path vs detected service health routes
    all_health = {h for s in cir.services for h in s.health_endpoints}
    for res in cir.iac_resources:
        if res.resource_type in {"aws_lb_target_group", "aws_alb_target_group"}:
            hc_list = res.attributes.get("health_check") or []
            hc = hc_list[0] if isinstance(hc_list, list) and hc_list else hc_list
            if isinstance(hc, dict) and isinstance(hc.get("path"), str):
                hc_path = hc["path"]
                if all_health and hc_path != "/" and hc_path not in all_health:
                    findings.append(
                        DiagnosticFinding(
                            finding_id=_fid("CP-XLAYER-002", res.id, hc_path),
                            rule_id="CP-XLAYER-002",
                            title="ALB health check path not found in application routes",
                            category="communication",
                            severity=DiagnosticSeverity.HIGH,
                            description=(
                                f"{res.id} checks '{hc_path}', but detected app health routes are "
                                f"{sorted(all_health)}."
                            ),
                            affected_components=[res.id],
                            locations=[
                                SourceLocation(file_path=res.file_path, line_start=res.line_start)
                            ],
                            analysis_method="deterministic_rule",
                            verification_status=EpistemicStatus.FACT_STATIC_INFERRED,
                            remediation="Align ALB health_check.path with an actual 2xx endpoint.",
                        )
                    )

    # CP-XLAYER-005: Conflicting directive-backed ports within a service's own files
    for root, cand in sorted(facts.services.items()):
        if cand.static_site:
            continue
        ports_by_file: dict[str, set[int]] = {}
        for path, text in sorted(snapshot.files.items()):
            in_svc = (root == "." and "/" not in path) or path.startswith(root.rstrip("/") + "/")
            if in_svc or path == cand.dockerfile:
                found = evidenced_ports(text[:EXCERPT_CHARS])
                if found:
                    ports_by_file[path] = found
        distinct = {p for ps in ports_by_file.values() for p in ps}
        if len(distinct) > 1:
            claims = [
                ClaimRecord(
                    source=p,
                    value=",".join(str(x) for x in sorted(vals)),
                    location=SourceLocation(file_path=p),
                    epistemic_status=EpistemicStatus.FACT_DIRECT,
                )
                for p, vals in sorted(ports_by_file.items())
            ]
            findings.append(
                DiagnosticFinding(
                    finding_id=_fid("CP-XLAYER-005", root),
                    rule_id="CP-XLAYER-005",
                    title="Conflicting port declarations across repository files",
                    category="configuration",
                    severity=DiagnosticSeverity.WARNING,
                    description=(
                        f"Service '{cand.name}' has conflicting directive-backed ports "
                        f"{sorted(distinct)} across files."
                    ),
                    affected_components=[f"svc:{root}"],
                    locations=[SourceLocation(file_path=p) for p in sorted(ports_by_file)],
                    analysis_method="deterministic_rule",
                    verification_status=EpistemicStatus.CONFLICTING,
                    conflicting_claims=claims,
                    remediation="Clarify which port is the canonical runtime listener.",
                )
            )

    # CP-XLAYER-006: Compose host-port collisions (across both build and image services)
    compose_host_ports: list[int] = []
    for res in cir.iac_resources:
        if res.iac_source == "compose":
            for pm in res.attributes.get("ports") or []:
                if isinstance(pm, dict) and isinstance(pm.get("host_port"), int):
                    compose_host_ports.append(pm["host_port"])
    if not compose_host_ports:
        compose_host_ports = [p for s in cir.services for p in s.compose_host_ports]
    host_counts = Counter(compose_host_ports)
    for port, cnt in sorted(host_counts.items()):
        if cnt > 1:
            findings.append(
                DiagnosticFinding(
                    finding_id=_fid("CP-XLAYER-006", str(port)),
                    rule_id="CP-XLAYER-006",
                    title="Docker Compose host port collision",
                    category="communication",
                    severity=DiagnosticSeverity.BLOCKER,
                    description=f"Multiple Compose services publish host port {port}.",
                    analysis_method="deterministic_rule",
                    verification_status=EpistemicStatus.FACT_DIRECT,
                    remediation="Assign unique host ports to each Compose service.",
                )
            )

    # CP-XLAYER-007: Container runs as root (no non-root USER in final Dockerfile stage)
    for svc in cir.services:
        if (
            svc.dockerfile
            and not svc.static_site
            and (svc.docker_user is None or svc.docker_user.lower() in {"root", "0"})
        ):
            findings.append(
                DiagnosticFinding(
                    finding_id=_fid("CP-XLAYER-007", svc.id),
                    rule_id="CP-XLAYER-007",
                    title="Container image runs as root user",
                    category="iam_security",
                    severity=DiagnosticSeverity.WARNING,
                    description=(
                        f"{svc.dockerfile} does not set a non-root USER in its final stage."
                    ),
                    affected_components=[svc.id],
                    locations=[SourceLocation(file_path=svc.dockerfile)],
                    analysis_method="deterministic_rule",
                    verification_status=EpistemicStatus.FACT_DIRECT,
                    remediation=("Add a non-root USER instruction in the final Dockerfile stage."),
                )
            )

    return findings
