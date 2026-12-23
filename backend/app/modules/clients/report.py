"""A month of a client's applications in numbers they can check: what runs, what changed and who
agreed, how long something was away, and what AWS cost."""

from __future__ import annotations

import math
import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.actors import Actors
from app.core.errors import BadRequest, NotFound
from app.core.permissions import access_to
from app.models import (
    Alert,
    Approval,
    AWSAccount,
    Client,
    Commit,
    Deployment,
    Environment,
    Project,
    Server,
    SiteCheck,
    Team,
    TeamMember,
    UsageDay,
    User,
)
from app.modules.billing import clock
from app.modules.billing.usage import month_of, start_of
from app.modules.clients.schemas import (
    ReportEnvironment,
    ReportProject,
    ReportRead,
    ReportRelease,
)
from app.modules.clients.service import place_of
from app.modules.deployments.queries import kind_of
from app.modules.hours.schemas import stored as stored_hours
from app.modules.overview.service import health_of, running_in

MINUTE = timedelta(minutes=1)


def _whose(db: Session, client_id: uuid.UUID, user: User) -> Client:
    """For people of the team, and for those who were invited to this client."""
    client = db.get(Client, client_id)
    if client is None:
        raise NotFound("Client not found.")
    access = access_to(db, user, client.team_id)
    member = db.get_one(TeamMember, (client.team_id, user.id))
    if "team" not in access.permissions and member.client_id != client.id:
        raise NotFound("Client not found.")
    return client


def _window(month: date | None) -> tuple[date, date, datetime, datetime]:
    """First day, last day that is known, and the same as moments: from, and until before."""
    today = clock.today()
    first, last = month_of(month or today)
    if first > today:
        raise BadRequest("This month has not begun.")
    end = min(start_of(last) + timedelta(days=1), clock.now())
    return first, min(last, today), start_of(first), end


def _away(alerts: Iterable[Alert], begin: datetime, end: datetime) -> tuple[int, int]:
    """How often between these moments, and for how many minutes, begun ones counted."""
    times = [(max(a.opened_at, begin), min(a.closed_at or end, end)) for a in alerts]
    away = [math.ceil((until - since) / MINUTE) for since, until in times if until > since]
    return len(away), sum(away)


def _percent(minutes_down: int, begin: datetime, end: datetime) -> float | None:
    """Rounded down: 99.99 with one minute away in a month, and never 100."""
    ran = (end - begin) / MINUTE
    if ran < 1:
        return None
    return max(0.0, math.floor((1 - minutes_down / ran) * 10_000) / 100)


class _Month:
    """Everything of these environments in one month, read with a fixed number of queries."""

    def __init__(
        self, db: Session, ids: Sequence[uuid.UUID], begin: datetime, end: datetime, user: User
    ) -> None:
        self.goes_on = clock.now() - end < MINUTE
        self.live = running_in(db, list(ids))
        self.checks = {
            row.environment_id: row
            for row in db.scalars(select(SiteCheck).where(SiteCheck.environment_id.in_(ids)))
        }
        self.away: dict[uuid.UUID, list[Alert]] = defaultdict(list)
        self.open: dict[uuid.UUID, list[Alert]] = defaultdict(list)
        for alert in db.scalars(
            select(Alert).where(
                Alert.environment_id.in_(ids),
                Alert.opened_at < end,
                func.coalesce(Alert.closed_at, end) >= begin,
            )
        ):
            if alert.kind == "SITE_DOWN":
                self.away[alert.environment_id].append(alert)
            if alert.status == "OPEN":
                self.open[alert.environment_id].append(alert)
        self.done: dict[uuid.UUID, list[tuple[Deployment, Commit]]] = defaultdict(list)
        self.failed: dict[uuid.UUID, int] = defaultdict(int)
        rows = db.execute(
            select(Deployment, Commit)
            .join(Commit, Commit.id == Deployment.commit_id)
            .where(
                Deployment.environment_id.in_(ids),
                Deployment.status.in_(["SUCCESS", "FAILED", "TIMED_OUT"]),
                Deployment.completed_at >= begin,
                Deployment.completed_at < end,
            )
            .order_by(Deployment.completed_at.desc())
        ).all()
        for deployment, commit in rows:
            if deployment.status == "SUCCESS":
                self.done[deployment.environment_id].append((deployment, commit))
            else:
                self.failed[deployment.environment_id] += 1
        self.first = dict(
            db.execute(
                select(Deployment.environment_id, func.min(Deployment.completed_at))
                .where(Deployment.environment_id.in_(ids), Deployment.status == "SUCCESS")
                .group_by(Deployment.environment_id)
            ).all()
        )
        self.approvals = {
            row.deployment_id: row
            for row in db.scalars(
                select(Approval)
                .where(
                    Approval.deployment_id.in_([d.id for d, _ in rows]),
                    Approval.approved_by.is_not(None),
                    Approval.status.in_(["APPROVED", "CONSUMED"]),
                )
                .order_by(Approval.requested_at)
            )
        }
        self.actors = Actors(db, [row.approved_by for row in self.approvals.values()], user)
        self.spent: dict[uuid.UUID, tuple[Decimal, bool]] = {
            id_: (usd, bool(counted))
            for id_, usd, counted in db.execute(
                select(
                    UsageDay.environment_id,
                    func.sum(UsageDay.quantity),
                    func.bool_and(UsageDay.basis.is_not_distinct_from("aws")),
                )
                .where(
                    UsageDay.environment_id.in_(ids),
                    UsageDay.kind == "ENVIRONMENT",
                    UsageDay.basis.is_not(None),  # a server has no bill
                    UsageDay.day.between(begin.date(), (end - MINUTE).date()),
                )
                .group_by(UsageDay.environment_id)
            )
        }

    def releases(self, environment_id: uuid.UUID) -> list[ReportRelease]:
        found = []
        for deployment, commit in self.done[environment_id]:
            approval = self.approvals.get(deployment.id)
            by = approval and self.actors.of(
                approval.approved_by, approval.approved_with, by_rule=approval.in_advance
            )
            found.append(
                ReportRelease(
                    at=deployment.completed_at or deployment.created_at,
                    kind=kind_of(deployment),
                    commit_sha=commit.sha,
                    message=commit.message.split("\n", 1)[0][:200],
                    approved_by=by or None,
                )
            )
        return found


def _environment(
    environment: Environment,
    place: AWSAccount | Server | None,
    month: _Month,
    begin: datetime,
    end: datetime,
) -> ReportEnvironment:
    id_ = environment.id
    live = month.live.get(id_)
    check = month.checks.get(id_)
    began = month.first.get(id_)
    since = max(begin, began) if began else None
    watched = check is not None and check.checked_at is not None
    outages, minutes = _away(month.away[id_], since, end) if since else (0, 0)
    sleeps = stored_hours(environment.hours).on
    usd = month.spent.get(id_)
    return ReportEnvironment(
        id=id_,
        name=environment.name,
        size=environment.size,
        url=(live.outputs or {}).get("url") if live else None,
        place=place_of(place) if place is not None else None,
        # how it is now says nothing about a month that is over
        health=health_of(environment, live, month.open[id_], check) if month.goes_on else None,
        watched=watched,
        outages=outages,
        minutes_down=minutes,
        answered_percent=_percent(minutes, since, end)
        if watched and since and not sleeps
        else None,
        releases=month.releases(id_),
        failed=month.failed[id_],
        aws_usd=round(usd[0], 2) if usd else None,
        aws_counted=usd[1] if usd else False,
    )


def read_report(db: Session, client_id: uuid.UUID, user: User, month: date | None) -> ReportRead:
    client = _whose(db, client_id, user)
    first, last, begin, end = _window(month)
    rows = db.execute(
        select(Environment, Project)
        .join(Project, Project.id == Environment.project_id)
        .where(
            Project.client_id == client.id,
            Project.status == "ACTIVE",
            Environment.preview_of_id.is_(None),
            Environment.archived_at.is_(None),
            Environment.created_at < end,
        )
        .order_by(Project.name, Project.id, Environment.created_at)
    ).all()
    seen = _Month(db, [environment.id for environment, _ in rows], begin, end, user)
    accounts = {e.aws_account_id for e, _ in rows if e.aws_account_id}
    servers = {e.server_id for e, _ in rows if e.server_id}
    places: dict[uuid.UUID, AWSAccount | Server] = {
        row.id: row for row in db.scalars(select(AWSAccount).where(AWSAccount.id.in_(accounts)))
    }
    places |= {row.id: row for row in db.scalars(select(Server).where(Server.id.in_(servers)))}
    projects: dict[uuid.UUID, ReportProject] = {}
    for environment, project in rows:
        part = projects.setdefault(
            project.id,
            ReportProject(
                id=project.id, name=project.name, description=project.description, environments=[]
            ),
        )
        access = access_to(db, user, client.team_id, project_id=project.id, environment=environment)
        if "details" not in access.permissions:
            hidden = ReportEnvironment(
                id=environment.id,
                name=environment.name,
                size=environment.size,
                hidden=True,
            )
            part.environments.append(hidden)
            continue
        place = places.get(environment.aws_account_id or environment.server_id or uuid.UUID(int=0))
        part.environments.append(_environment(environment, place, seen, begin, end))
    costs = [
        e.aws_usd for part in projects.values() for e in part.environments if e.aws_usd is not None
    ]
    return ReportRead(
        team=db.get_one(Team, client.team_id).name,
        client=client.name,
        language=client.report_language,
        first=first,
        last=last,
        projects=list(projects.values()),
        aws_usd=sum(costs, Decimal(0)) if costs else None,
    )
