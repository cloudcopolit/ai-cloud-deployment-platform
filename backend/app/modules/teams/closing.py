"""The end of a team (ADR-073). An owner ends it when nothing of it runs any more: what ran was
destroyed, or detached and goes on without CloudPilot. Invoices and the log stay, because the law
and the log's purpose ask for them; people lose their access at once."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import Request
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.alerts import tell
from app.core import audit
from app.core.config import settings
from app.core.errors import BadRequest, Conflict
from app.core.permissions import require
from app.db.tenancy import beyond_own_teams
from app.models import (
    AssistantQuestion,
    AWSAccount,
    Deployment,
    Environment,
    Invoice,
    Project,
    RoleOverride,
    Server,
    Subscription,
    Team,
    TeamInvitation,
    TeamMember,
    User,
)
from app.models.deployment import IN_PROGRESS
from app.modules.billing import clock, invoices, usage
from app.modules.billing.catalog import IN_FORCE, subscription_of
from app.modules.code import service as code
from app.modules.environments.lookup import applied_deployment
from app.modules.teams.schemas import ClosingRead, StillThere
from app.modules.tokens import service as tokens

NOBODY_LEFT = "Everybody has left this team."
CLOSED = "This team was closed."


# ───────────────────────── what it takes ─────────────────────────
def _still_there(db: Session, team_id: uuid.UUID) -> list[StillThere]:
    """Environments with something in them, also what a failed deployment left behind."""
    rows = db.execute(
        select(Environment, Project)
        .join(Project, Project.id == Environment.project_id)
        .where(Project.team_id == team_id, Environment.archived_at.is_(None))
        .order_by(Project.name, Environment.name)
    ).all()
    moving = set(
        db.scalars(
            select(Deployment.environment_id).where(
                Deployment.environment_id.in_([environment.id for environment, _ in rows]),
                Deployment.status.in_(IN_PROGRESS),
            )
        )
    )
    return [
        StillThere(
            project_id=project.id,
            project=project.name,
            environment_id=environment.id,
            environment=environment.name,
            moving=environment.id in moving,
        )
        for environment, project in rows
        if environment.id in moving or applied_deployment(db, environment.id) is not None
    ]


def _open_invoices(db: Session, team_id: uuid.UUID) -> list[Invoice]:
    return list(
        db.scalars(
            select(Invoice)
            .where(Invoice.team_id == team_id, Invoice.status == "OPEN")
            .order_by(Invoice.number)
        )
    )


def owes(db: Session, team_id: uuid.UUID) -> bool:
    """Whether there is, or could still be, something to pay."""
    found = subscription_of(db, team_id)
    paying = settings.billing_enabled and found is not None and found[1].code != "FREE"
    return paying or bool(_open_invoices(db, team_id))


def read(db: Session, team_id: uuid.UUID, user: User) -> ClosingRead:
    require(db, user, team_id, "own")
    servers = db.scalars(
        select(Server.name).where(Server.team_id == team_id, Server.status == "ACTIVE")
    )
    accounts = db.scalars(
        select(AWSAccount.aws_account_id).where(
            AWSAccount.team_id == team_id, AWSAccount.status != "DISCONNECTED"
        )
    )
    return ClosingRead(
        still_there=_still_there(db, team_id),
        open_invoices=[invoices.summary(row) for row in _open_invoices(db, team_id)],
        servers=sorted(servers),
        aws_accounts=sorted(accounts),
    )


# ───────────────────────── closing ─────────────────────────
def close(
    db: Session, team_id: uuid.UUID, user: User, name: str, request: Request | None = None
) -> uuid.UUID | None:
    """Returns the last invoice if there is one to pay first; then the owner comes back."""
    require(db, user, team_id, "own")
    with beyond_own_teams(db, "nobody is in the team any more when the last steps come"):
        return _close(db, team_id, user, name, request)


def _close(
    db: Session, team_id: uuid.UUID, user: User, name: str, request: Request | None
) -> uuid.UUID | None:
    team = db.get_one(Team, team_id, with_for_update=True, populate_existing=True)
    if name != team.name:
        raise BadRequest("Type the name of the team to close it.")
    if left := _still_there(db, team_id):
        named = ", ".join(f"{one.project} / {one.environment}" for one in left)
        raise Conflict(
            f"Something still runs: {named}. Destroy it, or detach it to let it go on without "
            "CloudPilot."
        )
    if settings.billing_enabled:
        _last_invoices(db, team)
    if owed := _open_invoices(db, team_id):
        db.commit()  # the last invoice stays, whatever they decide
        return owed[0].id
    now = datetime.now(UTC)
    audit.record(
        db,
        team_id=team.id,
        action="TEAM_CLOSED",
        target_type="team",
        target_id=team.id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={"team": team.name},
    )
    tokens.end_all(db, team_id=team.id)
    code.end_all(db, team_id=team.id)
    db.execute(delete(AssistantQuestion).where(AssistantQuestion.team_id == team.id))
    projects = select(Project.id).where(Project.team_id == team.id)
    db.execute(delete(RoleOverride).where(RoleOverride.project_id.in_(projects)))
    db.execute(delete(TeamMember).where(TeamMember.team_id == team.id))
    close_down(db, team, now, why=CLOSED)
    db.commit()
    return None


def _last_invoices(db: Session, team: Team) -> None:
    """The month before, if its invoice was not written yet, and this one until yesterday."""
    today = clock.today()
    first = today.replace(day=1)
    before = usage.month_of(first - timedelta(days=1))
    periods = [before]
    if today > first:
        periods.append((first, today - timedelta(days=1)))
    for start, end in periods:
        there = select(Invoice.id).where(
            Invoice.team_id == team.id, Invoice.period_start == start, Invoice.status != "VOID"
        )
        if db.scalar(there.limit(1)) is None:
            invoices.issue(db, team, start, end)


def close_down(db: Session, team: Team, now: datetime, *, why: str = NOBODY_LEFT) -> None:
    """Nobody is left who could work with it, so nothing of it may work either. The caller
    commits."""
    team.paused_at, team.paused_reason, team.closed_at = now, why, now
    db.execute(
        update(Subscription)
        .where(Subscription.team_id == team.id, Subscription.status.in_(IN_FORCE))
        .values(status="CANCELLED", ended_at=now)
    )
    tell.stop_telling(db, team_id=team.id)
    db.execute(update(Project).where(Project.team_id == team.id).values(status="ARCHIVED"))
    db.execute(
        update(AWSAccount).where(AWSAccount.team_id == team.id).values(status="DISCONNECTED")
    )
    db.execute(
        update(Server)
        .where(Server.team_id == team.id, Server.status != "REVOKED")
        .values(status="REVOKED", revoked_at=now, join_token_hash=None, join_expires_at=None)
    )
    db.execute(
        update(TeamInvitation)
        .where(TeamInvitation.team_id == team.id, TeamInvitation.accepted_at.is_(None))
        .values(revoked_at=now)
    )
