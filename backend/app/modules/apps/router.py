from typing import Annotated, Any
from urllib.parse import parse_qsl
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import JSONResponse

from app.core.dependencies import DbSession
from app.modules.apps import clients, service
from app.modules.apps.schemas import (
    Allow,
    Allowed,
    AppsRead,
    Keys,
    Registered,
    Wish,
    WishRead,
)
from app.modules.auth.dependencies import CurrentUser, SignedInPerson

router = APIRouter(tags=["apps"])
_KEEP = {"Cache-Control": "public, max-age=3600"}


# ───────────────────────── for the page of consent ─────────────────────────
@router.post("/oauth/wish", response_model=WishRead)
def read_wish(data: Wish, db: DbSession, person: SignedInPerson) -> WishRead:
    """Which app asks, for what, and where the key would go."""
    return service.read_wish(db, person, data)


@router.post("/oauth/allow", response_model=Allowed)
def allow_app(data: Allow, db: DbSession, person: SignedInPerson, request: Request) -> Allowed:
    """Let the app in, for one team. Only a person who is signed in can."""
    return service.allow(db, person, data, request)


# ───────────────────────── for apps ─────────────────────────
@router.get("/.well-known/oauth-protected-resource", include_in_schema=False)
@router.get("/.well-known/oauth-protected-resource/{rest:path}", include_in_schema=False)
def about_the_resource() -> JSONResponse:
    return JSONResponse(service.about_the_resource(), headers=_KEEP)


@router.get("/.well-known/oauth-authorization-server", include_in_schema=False)
@router.get("/.well-known/oauth-authorization-server/{rest:path}", include_in_schema=False)
def about_signing_in() -> JSONResponse:
    return JSONResponse(service.about_signing_in(), headers=_KEEP)


@router.post("/oauth/register", response_model=Registered, status_code=status.HTTP_201_CREATED)
def register(data: clients.About) -> Registered:
    """The older way for an app to say who it is (RFC 7591)."""
    client = clients.register(data)
    return Registered(
        client_id=client.id, client_name=client.name, redirect_uris=list(client.redirect_uris)
    )


async def _form(request: Request) -> dict[str, str]:
    """Programs send this as a form. The body is small: the middleware saw to that."""
    return dict(parse_qsl((await request.body()).decode("utf-8", "replace"), max_num_fields=20))


Form = Annotated[dict[str, str], Depends(_form)]


@router.post(
    "/oauth/token",
    response_model=Keys,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/x-www-form-urlencoded": {"schema": {"type": "object"}}},
        }
    },
)
def give_keys(form: Form, db: DbSession) -> Any:
    """A code, or the key for the next hour, becomes a key for /mcp."""
    try:
        return service.give_keys(db, form)
    except service.OAuthProblem as exc:
        said = {"error": exc.error, "error_description": exc.message}
        return JSONResponse(said, status_code=400, headers={"Cache-Control": "no-store"})


@router.post("/oauth/revoke", include_in_schema=False)
def give_back(form: Form, db: DbSession) -> JSONResponse:
    service.give_back(db, form.get("token", ""))
    return JSONResponse({})


# ───────────────────────── for the team ─────────────────────────
@router.get("/teams/{team_id}/apps", response_model=AppsRead)
def list_apps(team_id: UUID, db: DbSession, user: CurrentUser) -> AppsRead:
    """Your connected apps; those of everybody for people who manage the team."""
    return service.list_apps(db, team_id, user)


@router.delete("/teams/{team_id}/apps/{app_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_app(
    team_id: UUID, app_id: UUID, db: DbSession, user: SignedInPerson, request: Request
) -> None:
    """End a connection. The app is out at once."""
    service.remove(db, team_id, app_id, user, request)
