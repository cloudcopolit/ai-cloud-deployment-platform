"""The first page after signing in. Its number of queries does not grow with the environments; only
the plans that wait are looked at one by one, and at most one waits in each environment."""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from app.alerts.site import SILENT_AFTER
from app.core.actors import Actors
from app.core.permissions import access_to, theirs
from app.deploy.live import live_deployments
from app.models import (
    Alert,
    Commit,
    Deployment,
    Environment,
    EnvironmentServer,
    Project,
    Server,
    SiteCheck,
    User,
)
from app.models.deployment import IN_PROGRESS
from app.models.team_member import TeamMember
from app.modules.deployments import queries
from app.modules.deployments.schemas import DeploymentEnvironment
from app.modules.overview.schemas import (
    Attention,
    EnvironmentOverview,
    Health,
    OverviewRead,
    RecentDeployment,
    RunningRelease,
    WaitingPlan,
)

MOST_ENVIRONMENTS, MOST_RECENT = 200, 8
WENT_WRONG = ("FAILED", "TIMED_OUT", "DESTROY_FAILED", "BLOCKED")
# these mean that visitors get nothing; the others are about how it runs
DOWN = ("SITE_DOWN", "NOT_RUNNING", "SERVER_SILENT")

_Place = tuple[Environment, Project]


def read(db: Session, user: User, project_id: uuid.UUID | None = None) -> OverviewRead:
    places = _places(db, user, project_id)
    ids = [environment.id for environment, _ in places]
    by_id = {environment.id: (environment, project) for environment, project in places}
    live = running_in(db, ids)
    latest = {
        d.environment_id: d
        for d in db.scalars(
            select(Deployment)
            .where(Deployment.environment_id.in_(ids))
            .ext(distinct_on(Deployment.environment_id))
            .order_by(Deployment.environment_id, Deployment.created_at.desc(), Deployment.id.desc())
        )
    }
    recent = _recent(db, places)
    shown = [*live.values(), *latest.values(), *recent]
    commits = {d.commit_id for d in shown}
    shas = {c.id: c.sha for c in db.scalars(select(Commit).where(Commit.id.in_(commits)))}
    actors = Actors(db, [d.created_by for d in shown], user)
    alerts = db.scalars(
        select(Alert)
        .where(Alert.environment_id.in_(ids), Alert.status == "OPEN")
        .order_by(Alert.opened_at)
    ).all()
    checks = {
        c.environment_id: c
        for c in db.scalars(select(SiteCheck).where(SiteCheck.environment_id.in_(ids)))
    }
    waiting = [d for d in latest.values() if d.status == "AWAITING_APPROVAL"]
    return OverviewRead(
        waiting=[
            _waiting(db, user, d, *by_id[d.environment_id], shas[d.commit_id], actors)
            for d in sorted(waiting, key=lambda d: d.created_at)
        ],
        attention=[
            *_alerts(alerts, by_id),
            *_silent(db, by_id, live, alerts),
            *_failed(latest.values(), by_id),
        ],
        environments=[
            _environment(
                environment,
                project,
                live.get(environment.id),
                latest.get(environment.id),
                [a for a in alerts if a.environment_id == environment.id],
                checks.get(environment.id),
                shas,
                actors,
            )
            for environment, project in places
        ],
        recent=[
            RecentDeployment(
                **queries.summary(
                    d, by_id[d.environment_id][0], shas[d.commit_id], actors
                ).model_dump(),
                project_name=by_id[d.environment_id][1].name,
            )
            for d in recent
        ],
    )


def _places(db: Session, user: User, project_id: uuid.UUID | None) -> Sequence[_Place]:
    query: Select[Environment, Project] = (
        select(Environment, Project)
        .join(Project, Project.id == Environment.project_id)
        .join(TeamMember, TeamMember.team_id == Project.team_id)
        .where(
            TeamMember.user_id == user.id,
            theirs(),
            Project.status == "ACTIVE",
            Environment.archived_at.is_(None),
            Environment.preview_of_id.is_(None),
        )
        .order_by(Project.name, Project.id, Environment.created_at)
        .limit(MOST_ENVIRONMENTS)
    )
    if user.token is not None:
        query = query.where(Project.team_id == user.token.team_id)
    if project_id is not None:
        query = query.where(Project.id == project_id)
    return [(environment, project) for environment, project in db.execute(query)]


def running_in(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, Deployment]:
    live = live_deployments()
    rows = db.scalars(
        select(Deployment)
        .join(live, live.c.id == Deployment.id)
        .where(Deployment.environment_id.in_(ids))
    )
    return {d.environment_id: d for d in rows}


def _recent(db: Session, places: Sequence[_Place]) -> Sequence[Deployment]:
    return db.scalars(
        select(Deployment)
        .where(Deployment.environment_id.in_([environment.id for environment, _ in places]))
        .order_by(Deployment.created_at.desc(), Deployment.id.desc())
        .limit(MOST_RECENT)
    ).all()


def _label(environment: Environment) -> DeploymentEnvironment:
    return DeploymentEnvironment(
        id=environment.id,
        name=environment.name,
        size=environment.size,
    )


def health_of(
    environment: Environment, live: Deployment | None, alerts: list[Alert], check: SiteCheck | None
) -> Health:
    if live is None:
        return Health(state="nothing_runs")
    if environment.power != "ON":
        return Health(state="asleep", since=environment.power_since)
    down = next((alert for alert in alerts if alert.kind in DOWN), None)
    looked = check is not None and check.checked_at is not None
    seen = {"checked_at": check.checked_at, "result": check.result} if check and looked else {}
    if down is not None:
        return Health(state="failing", since=down.opened_at, **seen)
    # two or fewer bad answers in a row are not an alert yet, and not "healthy" either
    fine = check is not None and looked and check.streak > 0
    return Health(state="healthy" if fine else "unwatched", **seen)


def _environment(
    environment: Environment,
    project: Project,
    live: Deployment | None,
    latest: Deployment | None,
    alerts: list[Alert],
    check: SiteCheck | None,
    shas: dict[uuid.UUID, str],
    actors: Actors,
) -> EnvironmentOverview:
    release = live and RunningRelease(
        deployment_id=live.id,
        commit_sha=shas[live.commit_id],
        at=live.completed_at or live.created_at,
        by=queries.requested_by(live, actors),
    )
    unfinished = latest if latest is not None and latest.status in IN_PROGRESS else None
    removed = live is None and latest is not None and latest.status == "DESTROYED"
    on_aws = "aws" if environment.aws_account_id else None
    return EnvironmentOverview(
        environment=_label(environment),
        team_id=project.team_id,
        project_id=project.id,
        project_name=project.name,
        on="server" if environment.server_id else on_aws,
        url=(live.outputs or {}).get("url") if live else None,
        health=health_of(environment, live, alerts, check),
        release=release,
        removed_at=latest.completed_at if removed and latest else None,
        monthly_usd=(live.cost_estimate or {}).get("monthly_total") if live else None,
        open_alerts=len(alerts),
        open_deployment_id=unfinished.id if unfinished else None,
        open_deployment_status=unfinished.status if unfinished else None,
    )


def _waiting(
    db: Session,
    user: User,
    deployment: Deployment,
    environment: Environment,
    project: Project,
    sha: str,
    actors: Actors,
) -> WaitingPlan:
    access = access_to(db, user, project.team_id, project_id=project.id, environment=environment)
    variables = (deployment.config or {}).get("variables", {})
    return WaitingPlan(
        **queries.summary(deployment, environment, sha, actors).model_dump(),
        project_name=project.name,
        access="private" if variables.get("allowed_cidrs") else "public",
        plan_summary=deployment.plan_summary,
        monthly_change=(deployment.cost_estimate or {}).get("monthly_change"),
        your_decision=queries.your_decision(deployment, environment, access, user),
    )


# ───────────────────────── what needs a look ─────────────────────────
def _alerts(alerts: Sequence[Alert], places: dict[uuid.UUID, _Place]) -> list[Attention]:
    return [
        Attention(
            kind="alert",
            environment=_label(places[alert.environment_id][0]),
            project_id=places[alert.environment_id][1].id,
            project_name=places[alert.environment_id][1].name,
            text=alert.message,
            since=alert.opened_at,
        )
        for alert in alerts
    ]


def _silent(
    db: Session,
    places: dict[uuid.UUID, _Place],
    live: dict[uuid.UUID, Deployment],
    alerts: Sequence[Alert],
) -> list[Attention]:
    """A server that stopped calling is worth a look, also where nobody turned alerts on."""
    told = {alert.environment_id for alert in alerts if alert.kind == "SERVER_SILENT"}
    ids = [id_ for id_ in live if id_ not in told]
    late = datetime.now(UTC) - SILENT_AFTER
    silent = select(Environment.id, Server).where(
        Environment.id.in_(ids), Server.status == "ACTIVE", Server.last_seen_at < late
    )
    main = silent.join(Server, Server.id == Environment.server_id)
    others = silent.join(EnvironmentServer, EnvironmentServer.environment_id == Environment.id)
    others = others.join(Server, Server.id == EnvironmentServer.server_id)
    found = []
    for id_, server in [*db.execute(main), *db.execute(others)]:
        environment, project = places[id_]
        if server.last_seen_at is None:
            continue
        found.append(
            Attention(
                kind="silent",
                environment=_label(environment),
                project_id=project.id,
                project_name=project.name,
                text=f"The server {server.name} has stopped calling. It may be off, or without "
                "internet. What runs there may still run.",
                since=server.last_seen_at,
            )
        )
    return found


def _failed(latest: Iterable[Deployment], places: dict[uuid.UUID, _Place]) -> list[Attention]:
    found = []
    for d in latest:
        if d.status not in WENT_WRONG:
            continue
        environment, project = places[d.environment_id]
        found.append(
            Attention(
                kind="failed",
                environment=_label(environment),
                project_id=project.id,
                project_name=project.name,
                text=d.error_message or "The page of the deployment says why.",
                since=d.completed_at or d.created_at,
                deployment_id=d.id,
            )
        )
    return sorted(found, key=lambda item: item.since, reverse=True)
