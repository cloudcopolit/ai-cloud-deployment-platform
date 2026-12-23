import logging
from uuid import UUID

from fastapi import APIRouter, Request, Response, status
from fastapi.responses import RedirectResponse
from starlette.concurrency import run_in_threadpool

from app.alerts import aws
from app.core.config import settings
from app.core.dependencies import DbSession
from app.core.errors import BadRequest, CloudPilotError
from app.modules.alerts import service
from app.modules.alerts.schemas import (
    AlertsRead,
    ChannelCreate,
    ChannelCreated,
    ChannelRead,
    ChannelsRead,
    ChannelUpdate,
    SlackRequest,
    SlackStart,
)
from app.modules.auth.dependencies import CurrentUser, SignedInPerson

logger = logging.getLogger("cloudpilot.alerts")
router = APIRouter(tags=["alerts"])
MOST_BYTES = 256 * 1024  # what SNS sends at most


@router.get("/environments/{environment_id}/alerts", response_model=AlertsRead)
def list_alerts(environment_id: UUID, db: DbSession, user: CurrentUser) -> AlertsRead:
    return service.list_alerts(db, environment_id, user)


@router.get("/teams/{team_id}/channels", response_model=ChannelsRead)
def list_channels(team_id: UUID, db: DbSession, user: CurrentUser) -> ChannelsRead:
    return service.list_channels(db, team_id, user)


@router.post(
    "/teams/{team_id}/channels", response_model=ChannelCreated, status_code=status.HTTP_201_CREATED
)
def add_channel(
    team_id: UUID, data: ChannelCreate, db: DbSession, user: SignedInPerson, request: Request
) -> ChannelCreated:
    return service.add_channel(db, team_id, user, data, request)


@router.patch("/channels/{channel_id}", response_model=ChannelRead)
def change_channel(
    channel_id: UUID, data: ChannelUpdate, db: DbSession, user: SignedInPerson, request: Request
) -> ChannelRead:
    return service.change_channel(db, channel_id, user, data, request)


@router.delete("/channels/{channel_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_channel(channel_id: UUID, db: DbSession, user: SignedInPerson, request: Request) -> None:
    service.remove_channel(db, channel_id, user, request)


@router.post("/channels/{channel_id}/test", status_code=status.HTTP_202_ACCEPTED)
def test_channel(channel_id: UUID, db: DbSession, user: SignedInPerson) -> None:
    """Sends a message a moment later. How it went is in the list of channels."""
    service.test_channel(db, channel_id, user)


@router.post("/teams/{team_id}/slack", response_model=SlackStart)
def start_slack(
    team_id: UUID, data: SlackRequest, db: DbSession, user: SignedInPerson
) -> SlackStart:
    return SlackStart(url=service.start_slack(db, team_id, user, data))


@router.get("/slack/callback", include_in_schema=False)
def finish_slack(
    db: DbSession,
    user: SignedInPerson,
    request: Request,
    code: str = "",
    state: str = "",
) -> RedirectResponse:
    """Where Slack sends the browser back to."""
    try:
        if not code:
            raise BadRequest("The channel was not connected.")
        team_id = service.finish_slack(db, user, code, state, request)
    except CloudPilotError as exc:
        logger.info("slack_not_connected", extra={"context": {"why": exc.message}})
        return RedirectResponse(f"{settings.frontend_url}/dashboard?slack=failed", 303)
    return RedirectResponse(f"{settings.frontend_url}/team/{team_id}?tab=notifications", 303)


@router.post("/webhooks/aws-alarms", status_code=status.HTTP_204_NO_CONTENT)
async def take_alarm(request: Request, db: DbSession) -> Response:
    """Amazon SNS brings alarms of customers' accounts. Its signature is what lets it in."""
    body = await request.body()
    if len(body) > MOST_BYTES:
        raise BadRequest("The message is too large.")
    await run_in_threadpool(aws.take, db, body)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
