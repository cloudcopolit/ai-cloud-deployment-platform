from uuid import UUID

from cloudpilot_ai.architecture import (
    CanvasEvent,
    ClarificationNeeded,
    clarify_workload,
    edit_architecture_turn,
    recommend_architecture,
)
from cloudpilot_ai.contracts import AnalysisReport, ArchitecturePlan, WorkloadProfile
from cloudpilot_ai.deployment import (
    build_ansible_artifact,
    build_deployment_artifact,
    build_terraform_artifact,
)
from cloudpilot_ai.prototype.architect import run_architecture_agent
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import BadRequest, NotFound
from app.core.permissions import check_team_role
from app.integrations.llm import build_gateway
from app.models import (
    Architecture,
    ArchitectureVersion,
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

    project = db.get(Project, repo.project_id)
    if not project:
        raise NotFound("Project not found.")

    check_team_role(db, user, project.team_id, "MEMBER")

    # Validate and reconstruct the AnalysisReport
    report = AnalysisReport.model_validate(analysis.analysis_data, strict=False)

    # The Architect: workload-parameterized recommendation when enabled or WorkloadProfile given.
    wp = (
        WorkloadProfile.model_validate(request.workload_profile.model_dump())
        if request.workload_profile is not None
        else None
    )
    if settings.architect_automated_archetypes or wp is not None:
        gw = build_gateway()
        plan = recommend_architecture(
            report,
            source_analysis_id=analysis.id,
            region=wp.region if wp is not None else request.region,
            workload_profile=wp,
            llm=gw if gw.available else None,
        )
    else:
        plan = run_architecture_agent(
            report=report, source_analysis_id=analysis.id, region=request.region
        )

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

    # Determine next version number
    max_ver = (
        db.scalar(
            select(func.max(ArchitectureVersion.version_number)).where(
                ArchitectureVersion.architecture_id == arch.id
            )
        )
        or 0
    )
    next_ver = max_ver + 1

    # Mark prior active versions as SUPERSEDED
    if max_ver > 0:
        prior_versions = db.scalars(
            select(ArchitectureVersion).where(
                ArchitectureVersion.architecture_id == arch.id,
                ArchitectureVersion.status.in_(["VALIDATED", "APPROVED"]),
            )
        ).all()
        for pv in prior_versions:
            pv.status = "SUPERSEDED"

    version = ArchitectureVersion(
        architecture_id=arch.id,
        version_number=next_ver,
        source_analysis_id=analysis.id,
        status="VALIDATED",
        architecture_data=plan.model_dump(mode="json"),
        created_by=user.id,
    )
    db.add(version)
    db.commit()
    db.refresh(version)

    return _to_version_read(version)


def get_architecture_version(
    db: Session,
    architecture_id: UUID,
    version_number: int,
    user: User,
) -> ArchitectureVersionRead:
    arch = db.get(Architecture, architecture_id)
    if not arch:
        raise NotFound("Architecture not found.")

    project = db.get(Project, arch.project_id)
    if not project:
        raise NotFound("Project not found.")

    check_team_role(db, user, project.team_id, "MEMBER")

    version = db.scalar(
        select(ArchitectureVersion).where(
            ArchitectureVersion.architecture_id == architecture_id,
            ArchitectureVersion.version_number == version_number,
        )
    )
    if not version:
        raise NotFound(f"Architecture version {version_number} not found.")

    return _to_version_read(version)


def list_project_architectures(
    db: Session,
    project_id: UUID,
    user: User,
) -> list[ArchitectureRead]:
    project = db.get(Project, project_id)
    if not project:
        raise NotFound("Project not found.")

    check_team_role(db, user, project.team_id, "MEMBER")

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
    request: ArchitectureClarifyRequest,
) -> ArchitectureClarifyResponse:
    """Phase 2 pre-step: extract a WorkloadProfile or return 2-3 high-signal questions."""
    gw = build_gateway()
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
    """Phase 3: Apply chat + drag-and-drop canvas edits, save a new version, and emit YAML."""
    arch = db.get(Architecture, architecture_id)
    if not arch:
        raise NotFound("Architecture not found.")
    project = db.get(Project, arch.project_id)
    if not project:
        raise NotFound("Project not found.")
    check_team_role(db, user, project.team_id, "MEMBER")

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
    gw = build_gateway()
    turn = edit_architecture_turn(
        plan,
        chat_message=request.chat_message,
        canvas_events=events,
        llm=gw if gw.available else None,
        use_sam=request.use_sam,
    )
    eff_format = "sam" if request.use_sam else request.format
    stack_name = f"{project.slug}-stack" if hasattr(project, "slug") else "cloudpilot-app"
    if eff_format == "terraform":
        artifact = build_terraform_artifact(
            turn.plan, stack_name=stack_name, network_mode=request.network_mode
        )
    elif eff_format == "ansible":
        artifact = build_ansible_artifact(turn.plan, stack_name=stack_name)
    else:
        artifact = build_deployment_artifact(
            turn.plan,
            stack_name=stack_name,
            use_sam=(eff_format == "sam"),
            network_mode=request.network_mode,
        )

    max_ver = (
        db.scalar(
            select(func.max(ArchitectureVersion.version_number)).where(
                ArchitectureVersion.architecture_id == arch.id
            )
        )
        or version_number
    )
    prior_versions = db.scalars(
        select(ArchitectureVersion).where(
            ArchitectureVersion.architecture_id == arch.id,
            ArchitectureVersion.status.in_(["VALIDATED", "APPROVED"]),
        )
    ).all()
    for pv in prior_versions:
        pv.status = "SUPERSEDED"

    new_version = ArchitectureVersion(
        architecture_id=arch.id,
        version_number=max_ver + 1,
        source_analysis_id=current.source_analysis_id,
        status="VALIDATED",
        architecture_data=turn.plan.model_dump(mode="json"),
        created_by=user.id,
    )
    db.add(new_version)
    db.commit()
    db.refresh(new_version)

    return ArchitectureEditResponse(
        version=_to_version_read(new_version),
        applied_ops=[op.model_dump(mode="json") for op in turn.applied_ops],
        conflicts=turn.conflicts,
        diff_summary=turn.diff_summary,
        template_yaml=artifact.template_yaml,
        validation=artifact.validation.model_dump(mode="json"),
        deploy_commands=artifact.deploy_commands,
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
    """Phase 4: Generate & validate CFN/SAM/Terraform for an ArchitectureVersion."""
    version_read = get_architecture_version(db, architecture_id, version_number, user)
    plan = ArchitecturePlan.model_validate(version_read.architecture_data, strict=False)
    mode = "external" if network_mode == "external" else "managed"
    eff_format = "sam" if use_sam else format
    if eff_format == "terraform":
        artifact = build_terraform_artifact(
            plan,
            stack_name="cloudpilot-app",
            network_mode=mode,  # type: ignore[arg-type]
        )
    elif eff_format == "ansible":
        artifact = build_ansible_artifact(plan, stack_name="cloudpilot-app")
    else:
        artifact = build_deployment_artifact(
            plan,
            stack_name="cloudpilot-app",
            use_sam=(eff_format == "sam"),
            network_mode=mode,  # type: ignore[arg-type]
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
