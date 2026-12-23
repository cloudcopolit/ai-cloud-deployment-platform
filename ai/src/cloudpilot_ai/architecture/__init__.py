"""The Architect: turns an AnalysisReport into an ArchitecturePlan.

Deterministic patterns first (ADR-023): a report that fits an automated archetype gets a plan
priced from the AWS price table and marked `automated`. Anything else falls back to the
prototype template, marked not automated, with the reasons it did not fit.
"""

from __future__ import annotations

from uuid import UUID

from cloudpilot_ai.architecture import web_app
from cloudpilot_ai.architecture.editor import (
    CanvasEvent,
    ChatEditIntent,
    ClarificationNeeded,
    EditOperation,
    EditSessionResult,
    apply_edits_and_merge,
    clarify_workload,
    edit_architecture_turn,
    parse_chat_edits,
)
from cloudpilot_ai.architecture.pricing import PriceTableMissing, load_price_table, load_prices
from cloudpilot_ai.architecture.recommender import (
    ComputeComparison,
    propose_architecture,
    recommend_architecture,
    recommend_compute_options,
)
from cloudpilot_ai.contracts import AnalysisReport, ArchitecturePlan, Finding, Severity
from cloudpilot_ai.prototype.architect import run_architecture_agent

__all__ = [
    "CanvasEvent",
    "ChatEditIntent",
    "ClarificationNeeded",
    "ComputeComparison",
    "EditOperation",
    "EditSessionResult",
    "apply_edits_and_merge",
    "clarify_workload",
    "design_architecture",
    "edit_architecture_turn",
    "load_price_table",
    "parse_chat_edits",
    "propose_architecture",
    "recommend_architecture",
    "recommend_compute_options",
]


def design_architecture(
    report: AnalysisReport, *, source_analysis_id: UUID, region: str = "us-east-1"
) -> ArchitecturePlan:
    fit = web_app.eligibility(report)
    reasons = list(fit.reasons)
    if fit.ok and fit.service is not None:
        try:
            prices = load_prices(region)
        except PriceTableMissing:
            reasons.append(f"there is no price table for {region} yet")
        else:
            return web_app.design(report, fit, source_analysis_id=source_analysis_id, prices=prices)
    plan = run_architecture_agent(
        report=report, source_analysis_id=source_analysis_id, region=region
    )
    note = Finding(
        code="NOT_AUTOMATED",
        severity=Severity.WARNING,
        message=(
            "Template proposal with illustrative costs; CloudPilot cannot deploy it yet because "
            + "; ".join(reasons)[:400]
            + "."
        ),
        suggested_action=(
            "Automated today: a static site, up to ten services and workers, PostgreSQL or "
            "MySQL, and Redis."
        ),
    )
    return plan.model_copy(
        update={"automated": False, "archetype": None, "risks": [note, *plan.risks]}
    )
