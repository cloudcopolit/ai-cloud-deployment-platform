"""A suggestion of the assistant, turned into something a person can judge and use. What a model
proposed is only a wish: here it becomes values of the environment's own settings, checked by the
same rules as the form, and then a plan that waits for approval like every other one."""

from __future__ import annotations

import uuid
from typing import Any

from cloudpilot_ai.assistant import Change, Proposal
from fastapi import Request
from sqlalchemy.orm import Session

from app.core.errors import BadRequest, CloudPilotError, Conflict, NotFound
from app.core.permissions import access_to
from app.models import Commit, Deployment, Environment, User
from app.modules.assistant.looks import Subject, one_deployment
from app.modules.assistant.schemas import SuggestedChange, SuggestionRead
from app.modules.deployments import service as deployments
from app.modules.deployments.schemas import RollbackDeploymentRequest
from app.modules.environments import service as environments
from app.modules.environments.lookup import environment_for, in_progress
from app.modules.environments.schemas import EnvironmentUpdateRequest, ServiceEstimate
from app.modules.environments.settings import EnvironmentSettings, merged

# setting -> its name in the settings, and for people
_SIZES = {
    "cpu": ("cpu", "Processor of one copy"),
    "memory": ("memory", "Memory of one copy"),
    "copies_min": ("min_tasks", "Copies that always run"),
    "copies_max": ("max_tasks", "Most copies under load"),
}


def _number(change: Change) -> int:
    try:
        return int(change.to)
    except ValueError:
        raise BadRequest(f"“{change.to}” is not a number.") from None


def _shown(setting: str, value: Any) -> str:
    if setting == "cpu":
        return f"{int(value) / 1024:g} vCPU"
    if setting == "memory":
        return f"{int(value) / 1024:g} GB"
    return str(value)


def _apply(
    settings: EnvironmentSettings, changes: list[Change], services: dict[str, ServiceEstimate]
) -> tuple[dict[str, Any], list[SuggestedChange]]:
    """The change of the settings, and the same for people. ``services``: with the size each has."""
    wanted: dict[str, Any] = {}
    shown = []
    for change in changes:
        before: Any
        after: Any
        if change.setting in _SIZES:
            key, label = _SIZES[change.setting]
            after = _number(change)
            # one of several services gets a size of its own, and so does a worker
            name = change.service
            if name and (len(services) > 1 or services[name].worker):
                own = wanted.setdefault("services", {}).setdefault(
                    name, services[name].size.model_dump()
                )
                before, own[key] = own[key], after
            else:
                before, wanted[key] = wanted.get(key, getattr(settings, key)), after
        elif change.setting == "database_size":
            label, before, after = (
                "Size of the database",
                settings.database.instance_class,
                change.to,
            )
            wanted.setdefault("database", {})["instance_class"] = after
        elif change.setting == "database_storage_max_gb":
            label, before = "Most storage of the database", f"{settings.database.max_storage_gb} GB"
            wanted.setdefault("database", {})["max_storage_gb"] = _number(change)
            after = f"{_number(change)} GB"
        else:
            port = _number(change)
            label, after = "Extra outgoing port", str(port)
            before = after if port in (443, *settings.egress_ports) else "closed"
            ports = wanted.setdefault("egress_ports", list(settings.egress_ports))
            ports.append(port)
        shown.append(
            SuggestedChange(
                setting=label,
                service=change.service,
                before=_shown(change.setting, before),
                after=_shown(change.setting, after),
            )
        )
    return wanted, shown


def _settings_change(
    db: Session, environment: Environment, user: User, proposal: Proposal
) -> tuple[dict[str, Any], list[SuggestedChange], float, float]:
    """Raises when the settings would not accept it."""
    now = environments.estimate_settings(db, environment.id, user, {})
    services = {one.name: one for one in now.services}
    if any(c.service and c.service not in services for c in proposal.changes):
        raise BadRequest("It names a service that does not exist.")
    settings = merged(environment.size, environment.settings, {})  # type: ignore[arg-type]
    wanted, shown = _apply(settings, proposal.changes, services)
    if all(change.before == change.after for change in shown):
        raise BadRequest("These are the settings already.")
    then = environments.estimate_settings(db, environment.id, user, wanted)
    return wanted, shown, now.monthly_usd, then.monthly_usd


def _stops(db: Session, environment: Environment, user: User, proposal: Proposal) -> str | None:
    """Why this person cannot use it now."""
    _, project = environment_for(db, environment.id, user)
    access = access_to(db, user, project.team_id, project_id=project.id, environment=environment)
    needed = {"deploy"} | ({"environments"} if proposal.kind == "settings" else set())
    if needed - access.permissions:
        return "Your role cannot do this here. An admin or owner of the team can."
    if in_progress(db, environment.id) is not None:
        return "Another deployment is under way or waits for approval. Finish it first."
    if proposal.kind != "go_back" and deployments.last_attempt(db, environment.id) is None:
        return "Nothing was deployed here yet."
    return None


def read(
    db: Session, environment: Environment, user: User, proposal: Proposal
) -> SuggestionRead | None:
    """None when it makes no sense here: then the answer stands without it."""
    found = SuggestionRead(kind=proposal.kind, why=proposal.why)
    try:
        if proposal.kind == "settings":
            _, found.changes, before, after = _settings_change(db, environment, user, proposal)
            if environment.server_id is None:
                found.monthly_before, found.monthly_after = before, after
        if proposal.kind == "go_back":
            target = _target(db, environment, user, proposal)
            found.commit_sha = db.get_one(Commit, target.commit_id).sha
        found.not_possible = _stops(db, environment, user, proposal)
    except CloudPilotError:
        return None
    return found


def _target(db: Session, environment: Environment, user: User, proposal: Proposal) -> Deployment:
    target = one_deployment(Subject(db, user, environment), proposal.deployment)
    if target.status != "SUCCESS":
        raise NotFound("Only a release that worked can come back.")
    return target


def use(
    db: Session,
    environment_id: uuid.UUID,
    user: User,
    proposal: Proposal,
    request: Request | None = None,
) -> uuid.UUID:
    """Make the plan. Nothing at the customer changes before somebody approves it."""
    environment, _ = environment_for(db, environment_id, user, "deploy")
    if reason := _stops(db, environment, user, proposal):
        raise Conflict(reason)
    if proposal.kind == "go_back":
        target = _target(db, environment, user, proposal)
        data = RollbackDeploymentRequest(target_deployment_id=target.id)
        return deployments.rollback_environment(db, environment.id, user, data, request).id
    if proposal.kind == "settings":
        wanted, *_ = _settings_change(db, environment, user, proposal)
        update = EnvironmentUpdateRequest(settings=wanted)
        environments.update_environment(db, environment.id, user, update, request)
        try:
            return deployments.deploy_again(db, environment.id, user, request).id
        except CloudPilotError as exc:
            raise Conflict(f"The settings are saved, but no plan was made: {exc.message}") from exc
    return deployments.deploy_again(db, environment.id, user, request).id
