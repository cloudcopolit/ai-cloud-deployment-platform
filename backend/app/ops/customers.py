"""Teams as support sees them: people, plan, connections, what failed. No secret, no source, no
log of an application; there is no function here that could read one."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select, tuple_
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.core.errors import BadRequest, Conflict, NotFound
from app.deploy.live import live_deployments
from app.models import (
    AiCall,
    AWSAccount,
    Deployment,
    Environment,
    LimitOverride,
    Plan,
    Project,
    Repository,
    RepositoryAnalysis,
    Server,
    StaffAuditLog,
    StaffUser,
    Subscription,
    Team,
    TeamMember,
    User,
)
from app.modules.billing import runs
from app.modules.support import service as support
from app.modules.teams.limits import OVERRIDES
from app.ops import work
from app.ops.permissions import require
from app.ops.record import record
from app.ops.schemas import (
    CustomerConnection,
    CustomerEnvironment,
    CustomerLimit,
    CustomerMember,
    CustomerPage,
    CustomerRead,
    CustomerRow,
    LimitSet,
    VisitStarted,
    WorkRow,
)

LOOK_IS_NOTED_FOR = timedelta(hours=1)


def _now() -> datetime:
    return datetime.now(UTC)


def position(before: str) -> tuple[datetime, uuid.UUID]:
    try:
        at, _, id_ = before.partition("_")
        return datetime.fromisoformat(at), uuid.UUID(id_)
    except ValueError:
        raise BadRequest("This page does not exist.") from None


def _team(db: Session, team_id: uuid.UUID, *, lock: bool = False) -> Team:
    team = db.get(Team, team_id, with_for_update=lock or None, populate_existing=lock)
    if team is None:
        raise NotFound("Team not found.")
    return team


def _subscription(db: Session, team_id: uuid.UUID) -> tuple[Subscription, Plan] | None:
    row = db.execute(
        select(Subscription, Plan)
        .join(Plan, Plan.id == Subscription.plan_id)
        .where(
            Subscription.team_id == team_id,
            Subscription.status.in_(["ACTIVE", "TRIALING", "PAST_DUE"]),
        )
        .limit(1)
    ).one_or_none()
    return (row[0], row[1]) if row else None


def is_paying(db: Session, team_id: uuid.UUID) -> bool:
    found = _subscription(db, team_id)
    return found is not None and found[0].price_at_subscription > 0


# ───────────────────────── reading ─────────────────────────
def find(
    db: Session, staff: StaffUser, *, search: str | None, before: str | None, limit: int = 50
) -> CustomerPage:
    require(staff, "customers")
    live = live_deployments()
    members = (
        select(func.count()).where(TeamMember.team_id == Team.id).correlate(Team).scalar_subquery()
    )
    projects = (
        select(func.count())
        .where(Project.team_id == Team.id, Project.status == "ACTIVE")
        .correlate(Team)
        .scalar_subquery()
    )
    running = (
        select(func.count())
        .select_from(live)
        .join(Environment, Environment.id == live.c.environment_id)
        .join(Project, Project.id == Environment.project_id)
        .where(Project.team_id == Team.id)
        .correlate(Team)
        .scalar_subquery()
    )
    last_work = (
        select(func.max(RepositoryAnalysis.created_at))
        .join(Repository, Repository.id == RepositoryAnalysis.repository_id)
        .join(Project, Project.id == Repository.project_id)
        .where(Project.team_id == Team.id)
        .correlate(Team)
        .scalar_subquery()
    )
    plan = (
        select(Plan.name)
        .join(Subscription, Subscription.plan_id == Plan.id)
        .where(
            Subscription.team_id == Team.id,
            Subscription.status.in_(["ACTIVE", "TRIALING", "PAST_DUE"]),
        )
        .limit(1)
        .correlate(Team)
        .scalar_subquery()
    )
    query = select(Team, plan, members, projects, running, last_work).order_by(
        Team.created_at.desc(), Team.id.desc()
    )
    if search:
        words = search.strip()
        like = f"%{words.replace('%', '').replace('_', chr(92) + '_')}%"
        people = (
            select(TeamMember.team_id)
            .join(User, User.id == TeamMember.user_id)
            .where(
                or_(User.email.ilike(like), User.name.ilike(like), User.github_login.ilike(like))
            )
        )
        query = query.where(or_(Team.name.ilike(like), Team.id.in_(people)))
    if before:
        query = query.where(tuple_(Team.created_at, Team.id) < position(before))
    rows = db.execute(query.limit(limit + 1)).all()
    customers = [
        CustomerRow(
            id=team.id,
            name=team.name,
            created_at=team.created_at,
            plan=plan_name,
            paused=team.paused_at is not None,
            members=n_members,
            projects=n_projects,
            live_environments=n_live,
            last_work_at=last_at,
        )
        for team, plan_name, n_members, n_projects, n_live, last_at in rows[:limit]
    ]
    last = customers[-1] if len(rows) > limit else None
    return CustomerPage(
        customers=customers, next=f"{last.created_at.isoformat()}_{last.id}" if last else None
    )


def _limits(db: Session, team_id: uuid.UUID, plan: Plan | None) -> list[CustomerLimit]:
    overrides = {
        row.limit_key: row
        for row in db.scalars(
            select(LimitOverride).where(
                LimitOverride.team_id == team_id,
                LimitOverride.ended_at.is_(None),
                LimitOverride.until > _now(),
            )
        )
    }
    by_project = (
        select(func.count().label("n"))
        .select_from(Environment)
        .join(Project, Project.id == Environment.project_id)
        .where(
            Project.team_id == team_id,
            Environment.archived_at.is_(None),
            Environment.preview_of_id.is_(None),
        )
        .group_by(Environment.project_id)
        .subquery()
    )
    used = {
        "max_projects": db.scalar(
            select(func.count())
            .select_from(Project)
            .where(Project.team_id == team_id, Project.status == "ACTIVE")
        ),
        "max_environments": db.scalar(select(func.max(by_project.c.n))) or 0,
        "ai_runs": runs.this_month(db, team_id),
    }
    planned = dict(plan.limits or {}) if plan else {}
    planned["ai_runs"] = runs.of_the_plan(db, team_id)
    return [
        CustomerLimit(
            key=key,
            plan=planned.get(key),
            override=overrides[key].value if key in overrides else None,
            until=overrides[key].until if key in overrides else None,
            used=used[key],
        )
        for key in OVERRIDES
    ]


def _connections(db: Session, team_id: uuid.UUID) -> list[CustomerConnection]:
    accounts = db.execute(
        select(AWSAccount.aws_account_id, AWSAccount.status, AWSAccount.last_verified_at)
        .where(AWSAccount.team_id == team_id)
        .order_by(AWSAccount.connected_at)
    )
    servers = db.execute(
        select(Server.name, Server.status, Server.last_seen_at)
        .where(Server.team_id == team_id, Server.status != "REVOKED")
        .order_by(Server.name)
    )
    repositories = db.execute(
        select(Repository.owner, Repository.name, Repository.access_mode)
        .join(Project, Project.id == Repository.project_id)
        .where(Project.team_id == team_id)
        .order_by(Repository.owner, Repository.name)
    )
    return [
        *(
            CustomerConnection(kind="aws", name=number, status=status, seen_at=at)
            for number, status, at in accounts
        ),
        *(
            CustomerConnection(kind="server", name=name, status=status, seen_at=at)
            for name, status, at in servers
        ),
        *(
            CustomerConnection(kind="repository", name=f"{owner}/{name}", status=mode, seen_at=None)
            for owner, name, mode in repositories
        ),
    ]


def _environments(db: Session, team_id: uuid.UUID) -> list[CustomerEnvironment]:
    live = live_deployments()
    newest = (
        select(Deployment.environment_id, Deployment.status)
        .ext(distinct_on(Deployment.environment_id))
        .order_by(Deployment.environment_id, Deployment.created_at.desc())
        .subquery()
    )
    rows = db.execute(
        select(
            Environment.id,
            Project.name,
            Environment.name,
            AWSAccount.aws_account_id,
            Server.name,
            newest.c.status,
            live.c.usd,
        )
        .join(Project, Project.id == Environment.project_id)
        .outerjoin(AWSAccount, AWSAccount.id == Environment.aws_account_id)
        .outerjoin(Server, Server.id == Environment.server_id)
        .outerjoin(newest, newest.c.environment_id == Environment.id)
        .outerjoin(live, live.c.environment_id == Environment.id)
        .where(Project.team_id == team_id, Environment.archived_at.is_(None))
        .order_by(Project.name, Environment.name)
    )
    return [
        CustomerEnvironment(
            id=id_,
            project=project,
            name=name,
            place=f"AWS {account}" if account else server,
            status=status,
            monthly_usd=usd,
        )
        for id_, project, name, account, server, status, usd in rows
    ]


def read(db: Session, staff: StaffUser, team_id: uuid.UUID) -> CustomerRead:
    """Noted in the staff log, once an hour per person: customers may ask who looked."""
    require(staff, "customers")
    team = _team(db, team_id)
    seen = db.scalar(
        select(StaffAuditLog.id)
        .where(
            StaffAuditLog.staff_id == staff.id,
            StaffAuditLog.team_id == team.id,
            StaffAuditLog.action == "CUSTOMER_OPENED",
            StaffAuditLog.created_at > _now() - LOOK_IS_NOTED_FOR,
        )
        .limit(1)
    )
    if seen is None:
        record(db, staff, "CUSTOMER_OPENED", "team", team.id, team_id=team.id, tell_team=False)
        db.commit()
    found = _subscription(db, team.id)
    people = db.execute(
        select(User.name, User.email, User.github_login, TeamMember.role)
        .join(TeamMember, TeamMember.user_id == User.id)
        .where(TeamMember.team_id == team.id)
        .order_by(TeamMember.joined_at)
    )
    since = _now() - timedelta(days=30)
    calls, usd = db.execute(
        select(func.count(), func.coalesce(func.sum(AiCall.cost_usd), 0)).where(
            AiCall.team_id == team.id, AiCall.created_at > since
        )
    ).one()
    consent = support.consent_of(db, team.id)
    failures: list[WorkRow] = work.rows(db, state="failed", team_id=team.id, limit=10)
    return CustomerRead(
        id=team.id,
        name=team.name,
        created_at=team.created_at,
        plan=found[1].name if found else None,
        paying=is_paying(db, team.id),
        paused_at=team.paused_at,
        paused_reason=team.paused_reason,
        members=[
            CustomerMember(name=name, email=email, github_login=login, role=role)
            for name, email, login, role in people
        ],
        limits=_limits(db, team.id, found[1] if found else None),
        connections=_connections(db, team.id),
        environments=_environments(db, team.id),
        failures=failures,
        support_until=consent.until if consent else None,
        ai_usd_30_days=float(usd or 0),
        ai_calls_30_days=calls,
    )


# ───────────────────────── changing ─────────────────────────
def _end_override(db: Session, team_id: uuid.UUID, key: str) -> bool:
    current = db.scalar(
        select(LimitOverride).where(
            LimitOverride.team_id == team_id,
            LimitOverride.limit_key == key,
            LimitOverride.ended_at.is_(None),
        )
    )
    if current is None:
        return False
    current.ended_at = _now()
    db.flush()
    return True


def set_limit(db: Session, staff: StaffUser, team_id: uuid.UUID, data: LimitSet) -> None:
    require(staff, "limits")
    team = _team(db, team_id, lock=True)
    if data.key not in OVERRIDES:
        raise BadRequest("There is no such limit.", details={"known": list(OVERRIDES)})
    _end_override(db, team.id, data.key)
    until = _now() + timedelta(days=data.days)
    db.add(
        LimitOverride(
            team_id=team.id,
            limit_key=data.key,
            value=data.value,
            until=until,
            reason=data.reason,
            made_by=staff.id,
        )
    )
    details = {"limit": data.key, "value": data.value, "until": until.date().isoformat()}
    record(
        db,
        staff,
        "LIMIT_SET",
        "team",
        team.id,
        team_id=team.id,
        reason=data.reason,
        details=details,
    )
    db.commit()


def end_limit(db: Session, staff: StaffUser, team_id: uuid.UUID, key: str, reason: str) -> None:
    require(staff, "limits")
    team = _team(db, team_id, lock=True)
    if not _end_override(db, team.id, key):
        raise NotFound("This team has the limit of its plan.")
    record(
        db,
        staff,
        "LIMIT_ENDED",
        "team",
        team.id,
        team_id=team.id,
        reason=reason,
        details={"limit": key},
    )
    db.commit()


def pause_now(db: Session, staff: StaffUser, team_id: uuid.UUID, reason: str) -> None:
    """The caller checked who may, and commits."""
    team = _team(db, team_id, lock=True)
    if team.paused_at is not None:
        raise Conflict("New work of this team is paused already.")
    team.paused_at, team.paused_reason = _now(), reason
    record(db, staff, "TEAM_PAUSED", "team", team.id, team_id=team.id, reason=reason)


def resume(db: Session, staff: StaffUser, team_id: uuid.UUID, reason: str) -> None:
    require(staff, "pause")
    team = _team(db, team_id, lock=True)
    if team.paused_at is None:
        raise Conflict("New work of this team is not paused.")
    team.paused_at = team.paused_reason = None
    record(db, staff, "TEAM_RESUMED", "team", team.id, team_id=team.id, reason=reason)
    db.commit()


def visit(db: Session, staff: StaffUser, team_id: uuid.UUID, reason: str) -> VisitStarted:
    """See the pages of a team as its members do, if an owner allows that now. In both logs."""
    require(staff, "work")
    team = _team(db, team_id)
    url = support.prepare(db, team.id, staff.id, staff.github_login, reason)
    record(db, staff, "SUPPORT_VISIT", "team", team.id, team_id=team.id, reason=reason)
    db.commit()
    return VisitStarted(url=url)
