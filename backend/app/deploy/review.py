"""The end of planning and the start of applying, the same for AWS and for a server: rules, who
has to look, and whether the approval still counts (ADR-029)."""

from __future__ import annotations

from sqlalchemy import select

from app.deploy import jobs, policy, standing
from app.models import Approval
from app.modules.environments.lookup import live_deployment


def conclude(
    job: jobs.DeploymentJob, summary: policy.PlanSummary, checks: list[policy.Check]
) -> None:
    """Block the plan, let it wait for a person, or use the approval given in advance."""
    d = job.deployment
    d.policy_results = policy.checks_json(checks)
    failed = [c for c in checks if not c.passed]
    job.step(
        "POLICY_CHECK",
        "FAILED" if failed else "SUCCESS",
        output={"checks": policy.checks_json(checks)},
        error=("POLICY_VIOLATION", "; ".join(c.message for c in failed)) if failed else None,
    )
    for old in job.db.scalars(
        select(Approval).where(Approval.deployment_id == d.id, Approval.status == "APPROVED")
    ):
        old.status = "SUPERSEDED"  # a new plan voids approvals of older plans
    monthly = (d.cost_estimate or {}).get("monthly_total")
    if failed:
        job.finish(
            "BLOCKED",
            error=("POLICY_VIOLATION", "The plan breaks a rule; it cannot be approved."),
        )
        job.audit("PLAN_BLOCKED", failed=[c.id for c in failed], monthly_cost=monthly)
        return
    job.audit("PLAN_CREATED", add=summary.add, monthly_cost=monthly)
    live = live_deployment(job.db, job.environment.id)
    allowed = standing.verdict(job.db, d, job.environment, job.project, live, summary)
    if allowed.approved_by is not None:
        standing.grant(job, allowed)
        return
    if allowed.reason:
        job.step("APPROVAL", "QUEUED", output={"needs_a_person": allowed.reason})
    job.finish("AWAITING_APPROVAL")


def use_approval(job: jobs.DeploymentJob) -> Approval | None:
    """Spend the approval of exactly this plan, or end the deployment (fail closed)."""
    if job.stopped():
        return None
    approval = job.db.scalar(
        select(Approval)
        .where(Approval.deployment_id == job.deployment.id, Approval.status == "APPROVED")
        .order_by(Approval.decided_at.desc())
        .limit(1)
    )
    if (
        approval is None
        or approval.consumed_at is not None
        or approval.plan_hash != job.deployment.plan_hash
        or (approval.expires_at is not None and approval.expires_at < jobs.now())
    ):
        job.fail(
            "APPROVAL", "APPROVAL_INVALID", "No valid, unexpired approval for this exact plan."
        )
        return None
    approval.status = "CONSUMED"
    approval.consumed_at = jobs.now()
    job.db.commit()
    return approval
