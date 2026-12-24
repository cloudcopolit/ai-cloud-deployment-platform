from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status

from app.core.dependencies import DbSession
from app.integrations.github_app import GitHubClient, get_github_client
from app.modules.auth.dependencies import CurrentUser
from app.modules.readiness import service
from app.modules.readiness.schemas import Proposal, PullRequestCreate, PullRequestCreated

router = APIRouter(prefix="/analyses/{analysis_id}", tags=["changes to the code"])
GitHub = Annotated[GitHubClient, Depends(get_github_client)]


@router.get("/proposal", response_model=Proposal)
def read_proposal(analysis_id: UUID, db: DbSession, user: CurrentUser, github: GitHub) -> Proposal:
    """What has to change in the code so that it runs in the cloud, and the Dockerfiles CloudPilot
    wrote for it."""
    return service.read(db, github, analysis_id, user)


@router.post(
    "/pull-request", response_model=PullRequestCreated, status_code=status.HTTP_201_CREATED
)
def open_pull_request(
    analysis_id: UUID,
    data: PullRequestCreate,
    db: DbSession,
    user: CurrentUser,
    github: GitHub,
    request: Request,
) -> PullRequestCreated:
    """The chosen files on a new branch, as a pull request that a person merges."""
    return service.open_pull_request(db, github, analysis_id, user, data, request)
