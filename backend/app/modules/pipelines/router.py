from uuid import UUID

from fastapi import APIRouter, Request, status

from app.core.dependencies import DbSession
from app.modules.auth.dependencies import CurrentUser
from app.modules.pipelines import service
from app.modules.pipelines.schemas import (
    PipelineSignedIn,
    PipelineSignIn,
    PipelinesRead,
    TrustCreate,
    TrustRead,
)

router = APIRouter(tags=["pipelines"])


@router.get("/environments/{environment_id}/pipelines", response_model=PipelinesRead)
def read_pipelines(environment_id: UUID, db: DbSession, user: CurrentUser) -> PipelinesRead:
    return service.read(db, environment_id, user)


@router.post(
    "/environments/{environment_id}/pipelines",
    response_model=TrustRead,
    status_code=status.HTTP_201_CREATED,
)
def trust_pipeline(
    environment_id: UUID, data: TrustCreate, db: DbSession, user: CurrentUser, request: Request
) -> TrustRead:
    return service.add(db, environment_id, user, data, request)


@router.delete(
    "/environments/{environment_id}/pipelines/{trust_id}", status_code=status.HTTP_204_NO_CONTENT
)
def remove_pipeline(
    environment_id: UUID, trust_id: UUID, db: DbSession, user: CurrentUser, request: Request
) -> None:
    service.remove(db, environment_id, trust_id, user, request)


@router.post("/pipelines/sign-in", response_model=PipelineSignedIn)
def sign_in(data: PipelineSignIn, db: DbSession, request: Request) -> PipelineSignedIn:
    """A run on GitHub Actions shows who it is and gets a key for one environment and one hour.
    Authenticated by GitHub's signature, not by a session."""
    return service.sign_in(db, data, request)
