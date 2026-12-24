from typing import Literal
from uuid import UUID

from cloudpilot_ai.architecture import (
    CanvasEvent,
    ClarificationNeeded,
    clarify_workload,
    edit_architecture_turn,
    propose_architecture,
)
from cloudpilot_ai.architecture.pricing import PriceTableMissing, load_prices
from cloudpilot_ai.architecture.reasons import DesignReasons, reasons_for
from cloudpilot_ai.automation import WEB_APP
from cloudpilot_ai.contracts import AnalysisReport, ArchitecturePlan, WorkloadProfile
from cloudpilot_ai.deployment import (
    DeploymentArtifact,
    build_ansible_artifact,
    build_deployment_artifact,
    build_terraform_artifact,
)
from cloudpilot_ai.prototype.architect import run_architecture_agent
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import BadRequest, NotFound
from app.core.permissions import get_project_for_user
from app.integrations.llm import gateway_for
from app.models import (
    Architecture,
    ArchitectureVersion,
    AWSAccount,
    Project,
    Repository,
    RepositoryAnalysis,
    User,
)
from app.modules.architectures.schemas import (
    ArchitectureClarifyRequest,
    ArchitectureClarifyResponse,
    ArchitectureEditRequest,
    ArchitectureEditResponse,
    ArchitectureGenerateRequest,
    ArchitectureRead,
    ArchitectureTemplateResponse,
    ArchitectureVersionRead,
)


def _to_version_read(v: ArchitectureVersion) -> ArchitectureVersionRead:
    cost_data = (v.architecture_data or {}).get("cost", {})
    monthly_cost = float(cost_data.get("monthly_total", 0.0))

    return ArchitectureVersionRead(
        id=v.id,
        architecture_id=v.architecture_id,
        version_number=v.version_number,
        source_analysis_id=v.source_analysis_id,
        status=v.status,
        architecture_data=v.architecture_data,
        created_by=v.created_by,
        created_at=v.created_at,
        monthly_cost=monthly_cost,
    )


def add_version(
    db: Session,
    architecture_id: UUID,
    plan: ArchitecturePlan,
    *,
    analysis_id: UUID | None,
    created_by: UUID | None,
) -> ArchitectureVersion:
    """The next version of an architecture; the ones before it are superseded. ``created_by`` is
    empty when the design followed new code by itself. The caller commits."""
    db.get(Architecture, architecture_id, with_for_update=True)  # numbers are given out in turn
    versions = select(ArchitectureVersion).where(
        ArchitectureVersion.architecture_id == architecture_id
    )
    for earlier in db.scalars(
        versions.where(ArchitectureVersion.status.in_(["VALIDATED", "APPROVED"]))
    ):
        earlier.status = "SUPERSEDED"
    newest = db.scalar(select(func.max(versions.subquery().c.version_number)))
    version = ArchitectureVersion(
        architecture_id=architecture_id,
        version_number=(newest or 0) + 1,
        source_analysis_id=analysis_id,
        status="VALIDATED",
        architecture_data=plan.model_dump(mode="json"),
        created_by=created_by,
    )
    db.add(version)
    db.flush()
    return version


def _home_of(db: Session, project: Project) -> str:
    """The region of the AWS account that this project may use, the working one first."""
    accounts = select(AWSAccount.default_region).where(
        AWSAccount.team_id == project.team_id,
        AWSAccount.status != "DISCONNECTED",
        or_(AWSAccount.client_id.is_(None), AWSAccount.client_id == project.client_id),
    )
    working_first = (AWSAccount.status == "ACTIVE").desc()
    home = db.scalar(accounts.order_by(working_first, AWSAccount.connected_at.desc()).limit(1))
    return home or "us-east-1"


def generate_architecture_proposal(
    db: Session,
    analysis_id: UUID,
    user: User,
    request: ArchitectureGenerateRequest,
) -> ArchitectureVersionRead:
    analysis = db.get(RepositoryAnalysis, analysis_id)
    if not analysis:
        raise NotFound("Analysis job not found.")

    allowed_statuses = {"SUCCESS", "BLOCKED"} if request.allow_blocked else {"SUCCESS"}
    if analysis.status not in allowed_statuses or not analysis.analysis_data:
        raise BadRequest("Analysis job has not completed successfully.")

    repo = db.get(Repository, analysis.repository_id)
    if not repo:
        raise NotFound("Repository not found.")

    project = get_project_for_user(db, user, repo.project_id, "develop")

    # Validate and reconstruct the AnalysisReport
    report = AnalysisReport.model_validate(analysis.analysis_data, strict=False)

    said = request.workload_profile
    region = (said and said.region) or request.region or _home_of(db, project)
    # The Architect: workload-parameterized recommendation when enabled or WorkloadProfile given.
    wp = WorkloadProfile.model_validate({**said.model_dump(), "region": region}) if said else None
    if settings.architect_automated_archetypes or wp is not None:
        gw = gateway_for(db, project.team_id)
        plan = propose_architecture(
            report,
            source_analysis_id=analysis.id,
            region=region,
            workload_profile=wp,
            llm=gw if gw.available else None,
        )
    else:
        plan = run_architecture_agent(report=report, source_analysis_id=analysis.id, region=region)

    # Look for existing active architecture for this project
    arch_name = request.name or f"{project.name} AWS Architecture"
    arch = db.scalar(
        select(Architecture).where(
            Architecture.project_id == project.id,
            Architecture.status == "ACTIVE",
        )
    )

    if not arch:
        arch = Architecture(
            project_id=project.id,
            name=arch_name,
            status="ACTIVE",
        )
        db.add(arch)
        db.flush()

    version = add_version(db, arch.id, plan, analysis_id=analysis.id, created_by=user.id)
    db.commit()
    db.refresh(version)

    return _to_version_read(version)


def version_for(
    db: Session, architecture_id: UUID, version_number: int, user: User
) -> ArchitectureVersion:
    arch = db.get(Architecture, architecture_id)
    if not arch:
        raise NotFound("Architecture not found.")

    get_project_for_user(db, user, arch.project_id)

    version = db.scalar(
        select(ArchitectureVersion).where(
            ArchitectureVersion.architecture_id == architecture_id,
            ArchitectureVersion.version_number == version_number,
        )
    )
    if not version:
        raise NotFound(f"Architecture version {version_number} not found.")
    return version


def get_architecture_version(
    db: Session,
    architecture_id: UUID,
    version_number: int,
    user: User,
) -> ArchitectureVersionRead:
    return _to_version_read(version_for(db, architecture_id, version_number, user))


def explain_version(
    db: Session, architecture_id: UUID, version_number: int, user: User
) -> DesignReasons:
    """What the design has to do and where that comes from, and how the ways to run it compare.
    Worked out from the stored report and design, so it fits one that was edited too."""
    version = version_for(db, architecture_id, version_number, user)
    analysis = db.get(RepositoryAnalysis, version.source_analysis_id)
    if analysis is None or not analysis.analysis_data:
        raise NotFound("The analysis of this design is not there any more.")
    plan = ArchitecturePlan.model_validate(version.architecture_data or {}, strict=False)
    try:
        prices = load_prices(plan.region)
    except PriceTableMissing:
        prices = None
    return reasons_for(
        AnalysisReport.model_validate(analysis.analysis_data, strict=False),
        plan,
        prices,
        analysis.user_answers,
    )


def list_project_architectures(
    db: Session,
    project_id: UUID,
    user: User,
) -> list[ArchitectureRead]:
    get_project_for_user(db, user, project_id)

    architectures = db.scalars(
        select(Architecture)
        .where(Architecture.project_id == project_id)
        .order_by(Architecture.created_at.desc())
    ).all()

    result: list[ArchitectureRead] = []
    for arch in architectures:
        ver_count = (
            db.scalar(
                select(func.count())
                .select_from(ArchitectureVersion)
                .where(ArchitectureVersion.architecture_id == arch.id)
            )
            or 0
        )

        latest_v = db.scalar(
            select(ArchitectureVersion)
            .where(ArchitectureVersion.architecture_id == arch.id)
            .order_by(ArchitectureVersion.version_number.desc())
        )

        latest_read = _to_version_read(latest_v) if latest_v else None

        result.append(
            ArchitectureRead(
                id=arch.id,
                project_id=arch.project_id,
                name=arch.name,
                status=arch.status,
                created_at=arch.created_at,
                updated_at=arch.updated_at,
                versions_count=ver_count,
                latest_version=latest_read,
            )
        )

    return result


def clarify_workload_requirements(
    db: Session,
    request: ArchitectureClarifyRequest,
) -> ArchitectureClarifyResponse:
    """Phase 2 pre-step: extract a WorkloadProfile or return 2-3 high-signal questions."""
    gw = gateway_for(db, None)
    outcome = clarify_workload(request.conversation_history, llm=gw if gw.available else None)
    if isinstance(outcome, ClarificationNeeded):
        return ArchitectureClarifyResponse(
            status="clarification_needed",
            questions=outcome.questions,
            inferred_partial=outcome.inferred_partial,
        )
    return ArchitectureClarifyResponse(
        status="ready",
        workload_profile=outcome.model_dump(mode="json"),
    )


def edit_architecture_version(
    db: Session,
    architecture_id: UUID,
    version_number: int,
    user: User,
    request: ArchitectureEditRequest,
) -> ArchitectureEditResponse:
    """Apply what somebody wrote or drew, as a new version."""
    arch = db.get(Architecture, architecture_id)
    if not arch:
        raise NotFound("Architecture not found.")
    project = get_project_for_user(db, user, arch.project_id, "develop")

    current = db.scalar(
        select(ArchitectureVersion).where(
            ArchitectureVersion.architecture_id == architecture_id,
            ArchitectureVersion.version_number == version_number,
        )
    )
    if not current:
        raise NotFound(f"Architecture version {version_number} not found.")

    plan = ArchitecturePlan.model_validate(current.architecture_data, strict=False)
    events = [CanvasEvent.model_validate(ev, strict=False) for ev in request.canvas_events]
    gw = gateway_for(db, project.team_id)
    turn = edit_architecture_turn(
        plan,
        chat_message=request.chat_message,
        canvas_events=events,
        llm=gw if gw.available else None,
    )

    new_version = add_version(
        db, arch.id, turn.plan, analysis_id=current.source_analysis_id, created_by=user.id
    )
    db.commit()
    db.refresh(new_version)

    return ArchitectureEditResponse(
        version=_to_version_read(new_version),
        applied_ops=[op.model_dump(mode="json") for op in turn.applied_ops],
        conflicts=turn.conflicts,
        diff_summary=turn.diff_summary,
    )


def _artifact(
    plan: ArchitecturePlan, format: str, network_mode: Literal["managed", "external"]
) -> DeploymentArtifact:
    """A template to start from. What CloudPilot deploys itself has real code (`/code`)."""
    if plan.archetype == WEB_APP and plan.automated:
        raise BadRequest(
            "CloudPilot deploys this design itself. Its tested code is at …/code, and as an "
            "archive at …/code.zip."
        )
    if format == "terraform":
        return build_terraform_artifact(
            plan, stack_name="cloudpilot-app", network_mode=network_mode
        )
    if format == "ansible":
        return build_ansible_artifact(plan, stack_name="cloudpilot-app")
    return build_deployment_artifact(
        plan, stack_name="cloudpilot-app", use_sam=format == "sam", network_mode=network_mode
    )


def get_architecture_template(
    db: Session,
    architecture_id: UUID,
    version_number: int,
    user: User,
    *,
    use_sam: bool = False,
    format: str = "cloudformation",
    network_mode: str = "managed",
) -> ArchitectureTemplateResponse:
    """A design that CloudPilot does not deploy, as a template to start from."""
    version_read = get_architecture_version(db, architecture_id, version_number, user)
    plan = ArchitecturePlan.model_validate(version_read.architecture_data, strict=False)
    artifact = _artifact(
        plan,
        "sam" if use_sam else format,
        "external" if network_mode == "external" else "managed",
    )
    return ArchitectureTemplateResponse(
        format=artifact.format,
        stack_name=artifact.stack_name,
        region=artifact.region,
        network_mode=artifact.network_mode,
        template_yaml=artifact.template_yaml,
        validation=artifact.validation.model_dump(mode="json"),
        deploy_commands=artifact.deploy_commands,
    )
