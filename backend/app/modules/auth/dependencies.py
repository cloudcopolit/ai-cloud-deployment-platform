from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.dependencies import DbSession
from app.core.errors import Forbidden
from app.core.one_time_secrets import API_TOKEN, SUPPORT_VISIT
from app.core.security import ACCESS_COOKIE, BACKGROUND_HEADER
from app.db.tenancy import act_for
from app.models import User
from app.modules.auth import sessions
from app.modules.support import service as support
from app.modules.tokens import service as api_tokens

bearer_scheme = HTTPBearer(auto_error=False)  # don't fail automatically; the cookie may exist


# what belongs to the person whose consent it is, and not to the team
_PERSONAL = "/assistant/"


def only_looks(request: Request) -> None:
    """Support sees pages and changes nothing, whatever the service behind a route would allow."""
    if request.method not in {"GET", "HEAD"}:
        raise Forbidden("CloudPilot's support can look at this and not change it.")
    if request.url.path.startswith(_PERSONAL):
        raise Forbidden("This belongs to a person and not to the team.")


def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: DbSession,
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    token = credentials.credentials if credentials else request.cookies.get(ACCESS_COOKIE)
    if not token:
        raise unauthorized

    if token.startswith(f"{API_TOKEN}_"):
        # only as a header: a browser never sends one of these by itself
        holder = api_tokens.sign_in(db, token) if credentials else None
        if holder is None or holder.token is None:
            raise unauthorized
        if holder.token.app and request.url.path != "/mcp":
            raise unauthorized  # the person let it in there and nowhere else
        request.state.api_token = holder.token.name  # for the audit log
        act_for(db, holder)
        return holder

    if token.startswith(f"{SUPPORT_VISIT}_"):
        guest = support.sign_in(db, token)
        if guest is None or guest.token is None:
            raise unauthorized
        only_looks(request)
        request.state.api_token = guest.token.name
        act_for(db, guest)
        return guest

    user = sessions.find(db, token, active=BACKGROUND_HEADER not in request.headers)
    if user is None:
        raise unauthorized
    user.token = None
    act_for(db, user)
    return user


def get_signed_in_person(user: Annotated[User, Depends(get_current_user)]) -> User:
    """For what a token must never do: more tokens, invitations, joining or leaving a team."""
    if user.token is not None:
        raise Forbidden("This needs a person who is signed in; a token cannot do it.")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
SignedInPerson = Annotated[User, Depends(get_signed_in_person)]
