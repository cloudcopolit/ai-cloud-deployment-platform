"""The deploy runner's part of a delivery (ADR-050): new code that passed its checks becomes a
deployment in the design a person approved, and a release that does not answer goes back."""

from __future__ import annotations

import logging

from cloudpilot_ai.architecture.follow import follow_design
from cloudpilot_ai.contracts import AnalysisReport, ArchitecturePlan
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import (
    CloudPilotError,
    Conflict,
    RateLimited,
    ServiceUnavailable,
    UpstreamError,
)
from app.models import (
    ArchitectureVersion,
    Delivery,
    Deployment,
    Environment,
    Project,
    RepositoryAnalysis,
)
from app.modules.architectures.service import add_version
from app.modules.delivery.progress import again, claim, end, is_held, is_too_old, move
from app.modules.deployments.service import Origin, go_back, release_version, version_of
from app.modules.environments.lookup import design_source, in_progress
from app.modules.environments.variables import needed_variables

logger = logging.getLogger("cloudpilot.deploy")


def _report(db: Session, analysis_id: object) -> AnalysisReport:
    analysis = db.get_one(RepositoryAnalysis, analysis_id)
    return AnalysisReport.model_validate(analysis.analysis_data or {}, strict=False)


def _start(
    db: Session, delivery: Delivery, environment: Environment, project: Project, live: Deployment
) -> Deployment | str:
    """The deployment, or why there is none."""
    assert delivery.analysis_id is not None  # noqa: S101 - set before a delivery is READY
    running = db.get_one(ArchitectureVersion, live.architecture_version_id)
    report = _report(db, delivery.analysis_id)
    followed = follow_design(
        ArchitecturePlan.model_validate(running.architecture_data or {}, strict=False),
        _report(db, running.source_analysis_id),
        report,
        source_analysis_id=delivery.analysis_id,
    )
    if not followed.plan.automated:
        risk = next((r.message for r in followed.plan.risks if r.code == "NOT_AUTOMATED"), "")
        return f"CloudPilot cannot deploy the new code by itself. {risk}".strip()
    version_id = running.id
    if not followed.same:
        version_id = add_version(
            db,
            running.architecture_id,
            followed.plan,
            analysis_id=delivery.analysis_id,
            created_by=delivery.requested_by,
        ).id
    news = [f"adds {', '.join(followed.added)}"] if followed.added else []
    news += [f"no longer needs {', '.join(followed.removed)}"] if followed.removed else []
    copy = environment.preview_of_id is not None
    if copy:
        news = []  # its admin allowed whatever fits the rules and the budget
    before = needed_variables(_report(db, live.analysis_id).model_dump(mode="json"))
    return release_version(
        db,
        environment,
        project,
        version_of(db, version_id, project, delivery.analysis_id),
        Origin(
            delivery.requested_by,
            automatic=True,
            needs_person=f"The new code {' and '.join(news)}." if news else None,
        ),
        # what the running release does without, the next one may as well
        known_missing=before,
    )


def _undo(db: Session, delivery: Delivery, environment: Environment, project: Project) -> None:
    """Queue the release before the one that did not answer."""
    problem = delivery.reason or "The new release did not answer its health check."
    try:
        go_back(db, environment, project, Origin(automatic=True))
        note = "CloudPilot is going back to the release before."
    except (RateLimited, ServiceUnavailable, UpstreamError):
        raise
    except CloudPilotError as exc:
        db.rollback()
        note = f"Going back was not possible: {exc.message}"
    end(db, delivery, "FAILED", f"{problem} {note}")


def _advance(db: Session, delivery: Delivery) -> None:
    environment = db.get_one(Environment, delivery.environment_id)
    project = db.get_one(Project, environment.project_id)
    if environment.archived_at is not None or project.status != "ACTIVE":
        end(db, delivery, "BLOCKED", "The environment was removed.")
        return
    current = in_progress(db, environment.id)
    if current is not None and current.status != "AWAITING_APPROVAL":
        again(db, delivery, 10, "Waits for the deployment that is changing this environment.")
        return
    if delivery.status == "UNDOING":
        _undo(db, delivery, environment, project)
        return
    live = design_source(db, environment)
    if live is None:
        end(
            db,
            delivery,
            "BLOCKED",
            f"Nothing runs in {environment.name}. Deploy it once from an architecture; after that, "
            "new code follows the design you approved.",
        )
        return
    outcome = _start(db, delivery, environment, project, live)
    if isinstance(outcome, str):
        db.rollback()
        end(db, delivery, "BLOCKED", outcome)
        return
    delivery.deployment_id = outcome.id
    move(db, delivery, "DEPLOYING")


def replan_next(db: Session) -> bool:
    """The plan of a deployment that failed before anything changed, once more, because staff asked
    for it (ADR-057). Everything is as its customer wanted it then, and the customer approves the
    new plan: no standing approval covers it. False: nothing was asked."""
    failed = db.scalar(
        select(Deployment)
        .where(Deployment.replan_at.is_not(None))
        .order_by(Deployment.replan_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if failed is None:
        return False
    failed.replan_at = None
    db.commit()
    environment = db.get_one(Environment, failed.environment_id)
    project = db.get_one(Project, environment.project_id)
    origin = Origin(failed.created_by)
    try:
        if environment.archived_at is not None or project.status != "ACTIVE":
            raise Conflict("The environment was removed.")
        if in_progress(db, environment.id) is not None:
            raise Conflict("Another deployment of this environment is under way.")
        if failed.rollback_target_id is not None:
            go_back(db, environment, project, origin, failed.rollback_target_id)
        else:
            version = version_of(db, failed.architecture_version_id, project, failed.analysis_id)
            release_version(
                db,
                environment,
                project,
                version,
                origin,
                allow_missing=True,  # as decided when it was asked for the first time
                image=None if failed.config.get("recipes") else failed.image_uri,
                promoted_from=failed.promoted_from_id,
            )
    except CloudPilotError as exc:
        db.rollback()
        audit.record(
            db,
            team_id=project.team_id,
            action="STAFF_DEPLOYMENT_NOT_RETRIED",
            target_type="deployment",
            target_id=failed.id,
            details={"environment": environment.name, "reason": exc.message},
        )
        db.commit()
    return True


def start_next(db: Session) -> bool:
    """One delivery that waits for the runner. False: none is due."""
    delivery = claim(db, ("READY", "UNDOING"))
    if delivery is None:
        return False
    if delivery.status == "READY" and is_held(db, delivery):
        return True
    try:
        _advance(db, delivery)
    except (
        Conflict,
        RateLimited,
        ServiceUnavailable,
        UpstreamError,
    ) as exc:  # it can work a little later
        db.rollback()
        if is_too_old(delivery):
            end(db, delivery, "FAILED", exc.message)
        else:
            again(db, delivery, 60, exc.message)
    except CloudPilotError as exc:  # something is missing: a person has to look
        db.rollback()
        end(db, delivery, "BLOCKED", exc.message)
    return True
