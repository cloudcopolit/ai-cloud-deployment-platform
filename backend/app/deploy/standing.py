"""Standing approval (ADR-050): what a person allowed for one environment in advance. It never
covers more than its words say, and it ends with that person's role."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import NotFound
from app.core.permissions import access_to
from app.deploy.jobs import DeploymentJob, now
from app.deploy.policy import PlanSummary
from app.models import Approval, Deployment, Environment, Project, User
from app.modules.delivery.schemas import StoredRule, stored

# What a new version of the code replaces. The address of a site's files is in its distribution.
_VERSION = ("aws_ecs_task_definition", frozenset({"create", "update", "replace", "delete"}))
_CONTAINER = ("container", frozenset({"update"}))  # on a customer's server
_SITE_VERSION = ("aws_cloudfront_distribution", frozenset({"update"}))


@dataclass(frozen=True)
class Verdict:
    approved_by: uuid.UUID | None  # None: a person has to look
    reason: str


def _apart_from_versions(variables: Mapping[str, Any]) -> dict[str, Any]:
    """The stack's input without the parts that name a version of the code."""
    site = variables.get("site")
    return {
        **variables,
        "site": site and {k: v for k, v in site.items() if k != "release"},
        "services": {
            name: {k: v for k, v in service.items() if k != "image"}
            for name, service in variables["services"].items()
        },
    }


def _only_versions(deployment: Deployment, live: Deployment | None, summary: PlanSummary) -> bool:
    if live is None or "services" not in live.config.get("variables", {}):
        return False
    new, running = deployment.config["variables"], live.config["variables"]
    if _apart_from_versions(new) != _apart_from_versions(running):
        return False
    allowed = dict([_VERSION, _CONTAINER, *([_SITE_VERSION] if new.get("site") else [])])
    return all(row["action"] in allowed.get(row["type"], ()) for row in summary.resources)


def _removes(summary: PlanSummary) -> list[str]:
    """Things that disappear or are made again; a new task definition always is."""
    return [
        row["address"]
        for row in summary.resources
        if row["action"] in {"delete", "replace"} and row["type"] != "aws_ecs_task_definition"
    ]


def _may_still_allow(
    db: Session, project: Project, environment: Environment, user_id: uuid.UUID
) -> bool:
    user = db.get_one(User, user_id)
    try:
        access = access_to(
            db, user, project.team_id, project_id=project.id, environment=environment
        )
    except NotFound:  # left the team
        return False
    return {"approve", "environments"} <= access.permissions


def _limits(
    rule: StoredRule, deployment: Deployment, live: Deployment | None, summary: PlanSummary
) -> str | None:
    """Why the rule does not cover this plan, or None."""
    if needs := deployment.config.get("needs_person"):
        return str(needs)
    only_versions = _only_versions(deployment, live, summary)
    if deployment.rollback_target_id is not None:
        return None if rule.undo_failed and only_versions else "Going back changes more than code."
    if rule.approval == "new_versions" and not only_versions:
        return "The plan changes more than the version of the code."
    if rule.approval == "within_rules" and (gone := _removes(summary)):
        return f"The plan removes or replaces {', '.join(gone[:3])}."
    return None


def verdict(
    db: Session,
    deployment: Deployment,
    environment: Environment,
    project: Project,
    live: Deployment | None,
    summary: PlanSummary,
) -> Verdict:
    """Whether a plan that passed every rule may be applied without a look. Only plans nobody
    asked for by hand are considered: who starts a deployment also reads its plan."""
    rule = stored(environment.delivery)
    undoing = deployment.rollback_target_id is not None
    if deployment.trigger_type != "AUTO":
        return Verdict(None, "")
    if rule.approval == "always" and not (undoing and rule.undo_failed):
        return Verdict(None, "This environment asks for a person's approval every time.")
    if rule.approved_by is None or not _may_still_allow(db, project, environment, rule.approved_by):
        return Verdict(None, "Whoever allowed this in advance is no longer an admin here.")
    if environment.four_eyes and deployment.created_by == rule.approved_by:
        return Verdict(None, "Two people are needed here, and one person would be both.")
    if environment.second_factor and not db.get_one(User, rule.approved_by).has_second_factor:
        return Verdict(None, "Whoever allowed this in advance signed in without a second factor.")
    if against := _limits(rule, deployment, live, summary):
        return Verdict(None, against)
    allowed = {
        "always": "going back to the release before",
        "new_versions": "new versions of the code",
        "within_rules": "changes within the rules and the budget",
    }["always" if undoing else rule.approval]
    return Verdict(rule.approved_by, f"Allowed in advance for {environment.name}: {allowed}.")


def grant(job: DeploymentJob, allowed: Verdict) -> None:
    """Record the approval like any other, for this exact plan, and let the plan be applied."""
    d, at = job.deployment, now()
    expires = at + timedelta(hours=settings.deploy_approval_ttl_hours)
    job.db.add(
        Approval(
            deployment_id=d.id,
            requested_by=allowed.approved_by,
            approved_by=allowed.approved_by,
            in_advance=True,
            status="APPROVED",
            reason=allowed.reason,
            decided_at=at,
            plan_hash=d.plan_hash,
            expires_at=expires,
        )
    )
    job.step("APPROVAL", "SUCCESS", output={"in_advance": allowed.reason})
    job.audit(
        "DEPLOYMENT_APPROVED",
        reason=allowed.reason,
        in_advance=True,
        approved_by=str(allowed.approved_by),
        expires_at=expires.isoformat(),
    )
    job.hand_over("APPLY_QUEUED")
