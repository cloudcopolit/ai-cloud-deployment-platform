"""Who may do what (ADR-052). Services ask for a permission, never for a role: a role is a name
for a set of permissions, and it can differ per project and per environment."""

import uuid
from dataclasses import dataclass
from typing import Literal, get_args

from sqlalchemy import ColumnElement, or_, select
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, NotFound
from app.models import Environment, Project, Repository, RoleOverride, Team, TeamMember, User

Permission = Literal[
    "view",  # projects, designs, plans, prices, states
    "team",  # its members, servers and accounts; not for people of one client
    "details",  # names of variables, logs, addresses of resources
    "develop",  # analyze, design
    "deploy",  # ask for a plan: a release, a promotion, a way back
    "approve",  # let a plan change the account
    "variables",  # values the application gets
    "environments",  # their settings, rules and end; projects as well
    "connections",  # AWS accounts, repositories, servers
    "members",
    "audit",
    "billing",
    "own",  # the team itself, its owners, and lifting a protection
]
TeamRole = Literal["VIEWER", "BILLING", "APPROVER", "DEVELOPER", "ADMIN", "OWNER"]

EVERYTHING: frozenset[Permission] = frozenset(get_args(Permission))
ROLES: dict[str, frozenset[Permission]] = {
    "VIEWER": frozenset({"view", "team", "details"}),
    "BILLING": frozenset({"view", "team", "billing"}),
    "APPROVER": frozenset({"view", "team", "details", "approve"}),
    "DEVELOPER": frozenset({"view", "team", "details", "develop", "deploy", "variables"}),
    "ADMIN": EVERYTHING - {"own", "billing"},
    "OWNER": EVERYTHING,
}
# While staff paused a team, or an invoice is late: look, tidy up, and stop paying for what runs.
WHILE_PAUSED: frozenset[Permission] = frozenset(
    {"view", "team", "details", "environments", "members", "audit", "billing", "own"}
)
UNPAID = (
    "An invoice was not paid in time. Your applications keep running, and everything works again "
    "the moment it is paid."
)
ASK_THEM = "Ask the team that invited you."
NEEDED: dict[str, str] = {
    "view": "see this",
    "team": "see the team as a whole",
    "details": "see the details of this environment",
    "develop": "analyze code or change a design",
    "deploy": "plan a deployment here",
    "approve": "approve a deployment here",
    "variables": "change variables here",
    "environments": "change projects or environments",
    "connections": "connect accounts or repositories",
    "members": "manage the team",
    "audit": "read the audit log",
    "billing": "decide what the team pays",
    "own": "do this; it is for owners",
}


@dataclass(frozen=True)
class Access:
    """What a person, or a token in their name, may do in one place."""

    role: str
    permissions: frozenset[Permission]
    paused: str | None = None  # why new work of the team waits


def _override(
    db: Session, user: User, project_id: uuid.UUID, environment_id: uuid.UUID | None
) -> tuple[str, bool] | None:
    """The closest exception to the team role, and whether it names this environment."""
    here = or_(RoleOverride.environment_id.is_(None), RoleOverride.environment_id == environment_id)
    found = db.scalar(
        select(RoleOverride)
        .where(RoleOverride.user_id == user.id, RoleOverride.project_id == project_id, here)
        .order_by(RoleOverride.environment_id.nulls_last())
        .limit(1)
    )
    return (found.role, found.environment_id is not None) if found else None


def _is_of(db: Session, project_id: uuid.UUID, client_id: uuid.UUID) -> bool:
    return db.scalar(select(Project.client_id).where(Project.id == project_id)) == client_id


def theirs() -> ColumnElement[bool]:
    """In a query that joins projects with the memberships of a person: leaves out the projects of
    other clients for somebody who was invited to one (ADR-088)."""
    return or_(TeamMember.client_id.is_(None), TeamMember.client_id == Project.client_id)


def access_to(
    db: Session,
    user: User,
    team_id: uuid.UUID,
    *,
    project_id: uuid.UUID | None = None,
    environment: Environment | None = None,
) -> Access:
    """404 for people outside the team, so other tenants' objects stay invisible (08 §3)."""
    member = db.execute(
        select(
            TeamMember.role,
            TeamMember.client_id,
            Team.paused_at,
            Team.paused_reason,
            Team.unpaid_since,
        )
        .join(Team, Team.id == TeamMember.team_id)
        .where(TeamMember.team_id == team_id, TeamMember.user_id == user.id)
    ).one_or_none()
    token = user.token
    if member is None or (token is not None and token.team_id != team_id):
        raise NotFound("Not found.")
    role, client_id, paused_at, paused_reason, unpaid_since = member
    paused = (paused_reason or "Ask support.") if paused_at else None
    if paused is None and unpaid_since is not None:
        paused = UNPAID
    if client_id is not None:
        if project_id is not None and not _is_of(db, project_id, client_id):
            raise NotFound("Not found.")
        paused = ASK_THEM if paused else None  # why is between the team and us
    named = False
    if project_id is not None and role != "OWNER":
        environment_id = environment.id if environment is not None else None
        if exception := _override(db, user, project_id, environment_id):
            role, named = exception
    permissions = ROLES.get(role, frozenset())
    if client_id is not None:
        permissions -= {"team"}
        if project_id is None:
            permissions &= {"view"}  # what they may do, they may do in projects of the client
    hidden = environment is not None and environment.restricted and not named
    if hidden and "environments" not in permissions:
        permissions &= {"view"}
    if token is not None:
        permissions &= token.permissions
        if token.visit_until is not None and environment is not None and environment.restricted:
            permissions &= {"view"}  # restricted for members means restricted for support
        only = token.environment_id
        if only is not None and (environment is None or environment.id != only):
            permissions &= {"view"}
    if paused is not None:
        permissions &= WHILE_PAUSED
    return Access(role, permissions, paused)


def require(
    db: Session,
    user: User,
    team_id: uuid.UUID,
    permission: Permission = "view",
    *,
    project_id: uuid.UUID | None = None,
    environment: Environment | None = None,
) -> Access:
    access = access_to(db, user, team_id, project_id=project_id, environment=environment)
    if access.paused and permission not in WHILE_PAUSED:
        raise Forbidden(
            f"CloudPilot paused new work of this team. {access.paused}", details={"paused": True}
        )
    if permission not in access.permissions:
        by = "This token" if user.token is not None else f"Your role ({access.role.lower()})"
        raise Forbidden(f"{by} may not {NEEDED[permission]}.", details={"permission": permission})
    return access


def needs_second_factor(user: User, what: str) -> None:
    """For environments that ask for one. GitHub and GitLab tell us, Google does not."""
    if user.token is not None:
        raise Forbidden(f"{what} takes a person who signed in with a second factor, not a token.")
    if not user.has_second_factor:
        raise Forbidden(
            f"{what} takes a second factor. Turn on two-factor authentication at GitHub or GitLab, "
            "then sign in here with it again."
        )


def get_project_for_user(
    db: Session, user: User, project_id: uuid.UUID, permission: Permission = "view"
) -> Project:
    """The project, if the caller's team owns it and they may do this in it (else 404/403)."""
    project = db.get(Project, project_id)
    if project is None:
        raise NotFound("Project not found.")
    require(db, user, project.team_id, permission, project_id=project.id)
    return project


def get_repository_for_user(
    db: Session, user: User, repository_id: uuid.UUID, permission: Permission = "view"
) -> tuple[Repository, Project]:
    """The repository and its project, scoped to the caller's team (else 404/403)."""
    repository = db.get(Repository, repository_id)
    if repository is None:
        raise NotFound("Repository not found.")
    project = get_project_for_user(db, user, repository.project_id, permission)
    return repository, project
