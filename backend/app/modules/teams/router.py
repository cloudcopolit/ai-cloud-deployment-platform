from uuid import UUID

from fastapi import APIRouter, Request, status

from app.core.dependencies import DbSession
from app.modules.auth.dependencies import CurrentUser, SignedInPerson
from app.modules.teams import closing, invitations, members, service
from app.modules.teams.schemas import (
    Closed,
    ClosingRead,
    ExceptionCreate,
    ExceptionRead,
    InvitationCreate,
    InvitationCreated,
    InvitationKey,
    InvitationPreview,
    InvitationRead,
    JoinedTeam,
    MemberUpdate,
    TeamClose,
    TeamCreate,
    TeamMemberRead,
    TeamRead,
    TeamUpdate,
)

router = APIRouter(tags=["teams"])


@router.get("/teams", response_model=list[TeamRead])
def get_user_teams(db: DbSession, user: CurrentUser) -> list[TeamRead]:
    return service.list_user_teams(db, user)


@router.post("/teams", response_model=TeamRead, status_code=status.HTTP_201_CREATED)
def create_new_team(data: TeamCreate, db: DbSession, user: SignedInPerson) -> TeamRead:
    return service.create_team(db, user, data)


@router.get("/teams/{team_id}", response_model=TeamRead)
def get_team_by_id(team_id: UUID, db: DbSession, user: CurrentUser) -> TeamRead:
    return service.get_team_details(db, team_id, user)


@router.patch("/teams/{team_id}", response_model=TeamRead)
def update_team_by_id(
    team_id: UUID, data: TeamUpdate, db: DbSession, user: CurrentUser, request: Request
) -> TeamRead:
    return service.update_team(db, team_id, user, data, request)


@router.get("/teams/{team_id}/closing", response_model=ClosingRead)
def what_closing_takes(team_id: UUID, db: DbSession, user: CurrentUser) -> ClosingRead:
    """What has to be destroyed, detached or paid before the team can end."""
    return closing.read(db, team_id, user)


@router.post("/teams/{team_id}/close", response_model=Closed)
def close_team(
    team_id: UUID, data: TeamClose, db: DbSession, user: SignedInPerson, request: Request
) -> Closed:
    """The end of the team for everybody. If there is a last invoice, it has to be paid first."""
    invoice_id = closing.close(db, team_id, user, data.name, request)
    return Closed(closed=invoice_id is None, invoice_id=invoice_id)


# ───────────────────────── members ─────────────────────────
@router.get("/teams/{team_id}/members", response_model=list[TeamMemberRead])
def get_team_members(team_id: UUID, db: DbSession, user: CurrentUser) -> list[TeamMemberRead]:
    return members.list_team_members(db, team_id, user)


@router.patch("/teams/{team_id}/members/{user_id}", response_model=TeamMemberRead)
def change_member_role(
    team_id: UUID,
    user_id: UUID,
    data: MemberUpdate,
    db: DbSession,
    user: CurrentUser,
    request: Request,
) -> TeamMemberRead:
    return members.change_role(db, team_id, user_id, user, data, request)


@router.delete("/teams/{team_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(
    team_id: UUID, user_id: UUID, db: DbSession, user: SignedInPerson, request: Request
) -> None:
    """Take somebody out of the team, or leave it. Their API tokens for this team stop working."""
    members.remove_member(db, team_id, user_id, user, request)


@router.get("/teams/{team_id}/exceptions", response_model=list[ExceptionRead])
def get_role_exceptions(team_id: UUID, db: DbSession, user: CurrentUser) -> list[ExceptionRead]:
    """Members with another role in one project or environment."""
    return members.list_exceptions(db, team_id, user)


@router.post(
    "/teams/{team_id}/exceptions",
    response_model=ExceptionRead,
    status_code=status.HTTP_201_CREATED,
)
def add_role_exception(
    team_id: UUID, data: ExceptionCreate, db: DbSession, user: CurrentUser, request: Request
) -> ExceptionRead:
    return members.add_exception(db, team_id, user, data, request)


@router.delete("/teams/{team_id}/exceptions/{exception_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_role_exception(
    team_id: UUID, exception_id: UUID, db: DbSession, user: CurrentUser, request: Request
) -> None:
    members.remove_exception(db, team_id, exception_id, user, request)


# ───────────────────────── invitations ─────────────────────────
@router.get("/teams/{team_id}/invitations", response_model=list[InvitationRead])
def get_open_invitations(team_id: UUID, db: DbSession, user: CurrentUser) -> list[InvitationRead]:
    return invitations.list_invitations(db, team_id, user)


@router.post(
    "/teams/{team_id}/invitations",
    response_model=InvitationCreated,
    status_code=status.HTTP_201_CREATED,
)
def invite_member(
    team_id: UUID, data: InvitationCreate, db: DbSession, user: SignedInPerson, request: Request
) -> InvitationCreated:
    """The answer holds the link for this one person. It is shown once."""
    return invitations.invite(db, team_id, user, data, request)


@router.delete(
    "/teams/{team_id}/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT
)
def withdraw_invitation(
    team_id: UUID, invitation_id: UUID, db: DbSession, user: SignedInPerson, request: Request
) -> None:
    invitations.withdraw(db, team_id, invitation_id, user, request)


@router.post("/invitations/preview", response_model=InvitationPreview)
def preview_invitation(
    data: InvitationKey, db: DbSession, user: SignedInPerson
) -> InvitationPreview:
    return invitations.preview(db, data.key, user)


@router.post("/invitations/accept", response_model=JoinedTeam)
def accept_invitation(
    data: InvitationKey, db: DbSession, user: SignedInPerson, request: Request
) -> JoinedTeam:
    return invitations.accept(db, data.key, user, request)
