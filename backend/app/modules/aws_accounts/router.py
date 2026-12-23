from uuid import UUID

from fastapi import APIRouter, Request, status

from app.core.dependencies import DbSession
from app.modules.auth.dependencies import CurrentUser
from app.modules.aws_accounts import service
from app.modules.aws_accounts.schemas import (
    AWSAccountConnectRequest,
    AWSAccountRead,
    AWSAccountUpdate,
    EgressIpRead,
    OnboardingRead,
)

router = APIRouter(tags=["aws accounts"])


@router.post(
    "/teams/{team_id}/aws-accounts",
    response_model=AWSAccountRead,
    status_code=status.HTTP_201_CREATED,
)
def connect_aws_account_to_team(
    team_id: UUID,
    data: AWSAccountConnectRequest,
    db: DbSession,
    user: CurrentUser,
    request: Request,
) -> AWSAccountRead:
    return service.connect_aws_account(db, team_id, user, data, request)


@router.get("/teams/{team_id}/aws-accounts", response_model=list[AWSAccountRead])
def get_team_aws_accounts(team_id: UUID, db: DbSession, user: CurrentUser) -> list[AWSAccountRead]:
    return service.list_team_aws_accounts(db, team_id, user)


@router.patch("/aws-accounts/{account_id}", response_model=AWSAccountRead)
def update_aws_account(
    account_id: UUID, data: AWSAccountUpdate, db: DbSession, user: CurrentUser, request: Request
) -> AWSAccountRead:
    return service.update_aws_account(db, account_id, user, data, request)


@router.get("/aws-accounts/{account_id}/onboarding", response_model=OnboardingRead)
def get_onboarding(account_id: UUID, db: DbSession, user: CurrentUser) -> OnboardingRead:
    """The CloudFormation template (and how to deploy it) for this account."""
    return service.onboarding(db, account_id, user)


@router.post("/aws-accounts/{account_id}/verify", response_model=AWSAccountRead)
def verify_aws_account(
    account_id: UUID, db: DbSession, user: CurrentUser, request: Request
) -> AWSAccountRead:
    """Real STS AssumeRole with the External ID; also proves it fails without it."""
    return service.verify_aws_account(db, account_id, user, request)


@router.get("/network/egress-ip", response_model=EgressIpRead)
def get_egress_ip(_: CurrentUser) -> EgressIpRead:
    return service.egress_ip()
