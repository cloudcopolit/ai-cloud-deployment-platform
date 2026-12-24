"""The infrastructure of a design, or of a deployment that was planned, as code to read and to take
along. It is written when somebody asks for it and stored nowhere: the same input always gives the
same text."""

from __future__ import annotations

import io
import zipfile
from uuid import UUID

from cloudpilot_ai.analysis.topology.raw import is_secret
from cloudpilot_ai.automation import WEB_APP
from cloudpilot_ai.contracts import ArchitecturePlan
from cloudpilot_ai.deployment.stack_inputs import start_order
from cloudpilot_ai.deployment.terraform import input_of_design, write_project
from sqlalchemy.orm import Session

from app.core.errors import BadRequest, NotFound
from app.deploy import tofu
from app.deploy.wiring import gaps_of
from app.models import ArchitectureVersion, Environment, RepositoryAnalysis, User
from app.modules.architectures.service import version_for
from app.modules.deployments.queries import deployment_for
from app.modules.environments.suggestions import suggest
from app.modules.environments.variables import needed_variables
from app.modules.terraform.schemas import CodeFile, CodeRead

# a file always gets the same time, so that the same code is the same archive
LONG_AGO = (1980, 1, 1, 0, 0, 0)


def _plan_of(version: ArchitectureVersion) -> ArchitecturePlan:
    plan = ArchitecturePlan.model_validate(version.architecture_data or {}, strict=False)
    if plan.archetype != WEB_APP or not plan.automated:
        raise BadRequest(
            "CloudPilot draws this design and does not deploy it, so there is no tested code for "
            "it. The page of the design has a template to start from."
        )
    return plan


def _read(name: str, files: dict[str, str]) -> CodeRead:
    return CodeRead(
        name=name,
        files=[
            CodeFile(path=path, content=content, shared=path.startswith("modules/"))
            for path, content in files.items()
        ],
    )


def code_of_design(db: Session, architecture_id: UUID, version_number: int, user: User) -> CodeRead:
    """In the smallest size, with what only a person knows left open."""
    version = version_for(db, architecture_id, version_number, user)
    plan = _plan_of(version)
    analysis = db.get(RepositoryAnalysis, version.source_analysis_id)
    report = (analysis.analysis_data if analysis else None) or {}
    names = needed_variables(report) | set(gaps_of(plan))
    known = suggest(sorted(names), report)
    secrets = {n for n in names if (known[n].kind == "secret" if n in known else is_secret(n))}
    given = input_of_design(
        plan,
        environment={n: known[n].value or "" if n in known else "" for n in names - secrets},
        secrets=secrets,
    )
    files = write_project(given, tofu.LIBRARY_DIR / "modules", order=start_order(plan))
    return _read(str(given["name_prefix"]), files)


def code_of_deployment(db: Session, deployment_id: UUID, user: User) -> CodeRead:
    """What this deployment applied, with its sizes, values and images."""
    deployment, _ = deployment_for(db, deployment_id, user, "details")
    given = (deployment.config or {}).get("variables") or {}
    if deployment.server_id is not None or "name_prefix" not in given:
        raise BadRequest("Only what CloudPilot deploys to AWS is infrastructure as code.")
    environment = db.get(Environment, deployment.environment_id)
    if environment is None:
        raise NotFound("Deployment not found.")
    order = (deployment.config or {}).get("start_order") or {}
    files = write_project(given, tofu.LIBRARY_DIR / "modules", order=order)
    return _read(f"{given['name_prefix']}-{environment.name}", files)


def as_archive(code: CodeRead) -> bytes:
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w", zipfile.ZIP_DEFLATED) as archive:
        for file in code.files:
            entry = zipfile.ZipInfo(f"{code.name}/{file.path}", LONG_AGO)
            entry.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(entry, file.content)
    return packed.getvalue()
