from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status

from app.core.dependencies import DbSession
from app.integrations.github_app import GitHubClient, get_github_client
from app.modules.auth.dependencies import CurrentUser
from app.modules.delivery import service
from app.modules.delivery.schemas import DeliveryOverview, DeliveryRule

router = APIRouter(prefix="/environments/{environment_id}", tags=["delivery"])


@router.get("/delivery", response_model=DeliveryOverview)
def get_delivery(environment_id: UUID, db: DbSession, user: CurrentUser) -> DeliveryOverview:
    """The environment's rule for new code, and what the latest commits led to."""
    return service.get_delivery(db, environment_id, user)


@router.put("/delivery", response_model=DeliveryOverview)
def set_delivery_rule(
    environment_id: UUID, data: DeliveryRule, db: DbSession, user: CurrentUser, request: Request
) -> DeliveryOverview:
    return service.set_rule(db, environment_id, user, data, request)


@router.post("/deliveries", response_model=DeliveryOverview, status_code=status.HTTP_202_ACCEPTED)
def deliver_newest_commit(
    environment_id: UUID,
    db: DbSession,
    user: CurrentUser,
    github: Annotated[GitHubClient, Depends(get_github_client)],
) -> DeliveryOverview:
    """Deploy the newest commit of the branch the environment follows."""
    return service.deliver_now(db, github, environment_id, user)
