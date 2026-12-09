"""Phase 8 Deterministic GroundingGate: verifies, deduplicates, and preserves conflicts."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Literal

from cloudpilot_ai.analysis.snapshot import Snapshot
from cloudpilot_ai.models.cir import CloudPilotIR
from cloudpilot_ai.models.findings import (
    ClaimRecord,
    DiagnosticFinding,
    DiagnosticSeverity,
    SourceLocation,
)
from cloudpilot_ai.ontology import EpistemicStatus


@dataclass
class VerificationReport:
    verified: list[DiagnosticFinding] = field(default_factory=list)
    rejected: list[DiagnosticFinding] = field(default_factory=list)
    duplicates_removed: int = 0
    conflicts_detected: int = 0


def _normalize_finding_id(f: DiagnosticFinding) -> str:
    locs = ",".join(sorted(loc.file_path for loc in f.locations))
    comps = ",".join(sorted(f.affected_components))
    digest = hashlib.sha256(f"{f.rule_id}|{comps}|{locs}|{f.title}".encode()).hexdigest()[:10]
    return f"{f.rule_id}-{digest}"


def verify_and_reconcile(
    deterministic_findings: list[DiagnosticFinding],
    llm_proposals: list[DiagnosticFinding],
    *,
    cir: CloudPilotIR,
    snapshot: Snapshot,
    enable_grounding_gate: bool = True,
) -> VerificationReport:
    """Verify LLM proposals against CIR & Snapshot; deduplicate and preserve conflicts."""
    known_files = set(snapshot.files) | set(snapshot.kinds)
    known_resources = {r.id for r in cir.iac_resources} | {s.id for s in cir.services}
    det_rules_by_comp: dict[tuple[str, str], DiagnosticFinding] = {}
    for f in deterministic_findings:
        for c in f.affected_components or ["*"]:
            det_rules_by_comp[(f.rule_id, c)] = f

    verified: list[DiagnosticFinding] = []
    rejected: list[DiagnosticFinding] = []
    seen_ids: set[str] = set()
    duplicates = 0
    conflicts = 0

    for f in deterministic_findings:
        fid = f.finding_id or _normalize_finding_id(f)
        if fid in seen_ids:
            duplicates += 1
            continue
        seen_ids.add(fid)
        if f.verification_status is EpistemicStatus.CONFLICTING:
            conflicts += 1
        verified.append(f)

    for prop in llm_proposals:
        if not enable_grounding_gate:
            fid = prop.finding_id or _normalize_finding_id(prop)
            if fid in seen_ids:
                duplicates += 1
                continue
            seen_ids.add(fid)
            verified.append(prop)
            continue

        # 1. Must cite at least one real file present in the snapshot
        if not prop.locations:
            rejected.append(
                prop.model_copy(update={"verification_status": EpistemicStatus.UNSUPPORTED})
            )
            continue

        valid_locs = True
        for loc in prop.locations:
            if loc.file_path not in known_files:
                valid_locs = False
                break
            if loc.line_start is not None and loc.file_path in snapshot.files:
                line_count = len(snapshot.files[loc.file_path].splitlines()) or 1
                if loc.line_start > line_count:
                    valid_locs = False
                    break
            if loc.resource_id and loc.resource_id not in known_resources:
                valid_locs = False
                break

        if not valid_locs:
            rejected.append(
                prop.model_copy(update={"verification_status": EpistemicStatus.UNSUPPORTED})
            )
            continue

        # 2. Must not reference nonexistent affected_components
        if any(
            c not in known_resources and not c.startswith("svc:") for c in prop.affected_components
        ):
            rejected.append(
                prop.model_copy(update={"verification_status": EpistemicStatus.UNSUPPORTED})
            )
            continue

        # 3. Preserve disagreements with deterministic rules as CONFLICTING rather than overwriting
        conflict_det = None
        for c in prop.affected_components or ["*"]:
            if (prop.rule_id, c) in det_rules_by_comp:
                conflict_det = det_rules_by_comp[(prop.rule_id, c)]
                break

        fid = _normalize_finding_id(prop)
        if fid in seen_ids:
            duplicates += 1
            continue
        seen_ids.add(fid)

        if conflict_det is not None and conflict_det.description != prop.description:
            conflicts += 1
            verified.append(
                prop.model_copy(
                    update={
                        "finding_id": fid,
                        "verification_status": EpistemicStatus.CONFLICTING,
                        "conflicting_claims": [
                            ClaimRecord(
                                source="deterministic_rule",
                                value=conflict_det.description[:250],
                                epistemic_status=conflict_det.verification_status,
                            ),
                            ClaimRecord(
                                source="selective_llm",
                                value=prop.description[:250],
                                location=SourceLocation(file_path=prop.locations[0].file_path),
                                epistemic_status=EpistemicStatus.LLM_INFERRED,
                            ),
                        ],
                    }
                )
            )
        else:
            verified.append(
                prop.model_copy(
                    update={
                        "finding_id": fid,
                        "verification_status": EpistemicStatus.LLM_INFERRED,
                    }
                )
            )

    return VerificationReport(
        verified=verified,
        rejected=rejected,
        duplicates_removed=duplicates,
        conflicts_detected=conflicts,
    )


def severity_rank(sev: DiagnosticSeverity | Literal["BLOCKER", "HIGH", "WARNING", "INFO"]) -> int:
    return {"BLOCKER": 0, "HIGH": 1, "WARNING": 2, "INFO": 3}[str(sev)]
