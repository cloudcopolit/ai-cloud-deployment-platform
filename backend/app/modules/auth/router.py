import logging
import secrets
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse

from app.core.config import settings
from app.core.dependencies import DbSession
from app.core.errors import CloudPilotError
from app.core.security import ACCESS_COOKIE, cookie_secure, set_access_cookie
from app.integrations import github
from app.models import User
from app.modules.auth import closing, service, sessions
from app.modules.auth.dependencies import CurrentUser, SignedInPerson
from app.modules.auth.return_to import page_of_ours
from app.modules.auth.schemas import (
    DevLoginRequest,
    EmailLoginRequest,
    Me,
    SupportGuest,
    TokenResponse,
    WaysIn,
)
from app.modules.code import service as gitlab
from app.modules.support import service as support

logger = logging.getLogger("cloudpilot.auth")

router = APIRouter(prefix="/auth", tags=["auth"])

STATE_COOKIE = "oauth_state"


def _go_and_come_back(url: str, state: str, next_page: str | None) -> RedirectResponse:
    """Remembers in this browser which answer to expect, and where the person wanted to go."""
    response = RedirectResponse(url)
    response.set_cookie(
        STATE_COOKIE,
        f"{state}|{page_of_ours(next_page)}",
        max_age=600,
        httponly=True,
        samesite="lax",
        secure=cookie_secure(),
    )
    return response


def _expected(request: Request, state: str | None) -> str | None:
    """The page to go to, if this is the answer this browser asked for."""
    remembered, _, next_page = (request.cookies.get(STATE_COOKIE) or "").partition("|")
    if not state or not remembered or not secrets.compare_digest(state, remembered):
        return None
    return page_of_ours(next_page)


def _sign_in(db: DbSession, request: Request, response: Response, user: User) -> str:
    key = sessions.start(db, user, request.cookies.get(ACCESS_COOKIE))
    set_access_cookie(response, key, settings.session_hours * 3600)
    return key


@router.get("/ways", response_model=WaysIn)
def ways_in() -> WaysIn:
    """For the page to sign in on: it offers what is set up here."""
    return WaysIn(
        gitlab=bool(settings.gitlab_client_id and settings.gitlab_client_secret),
        google=bool(settings.google_client_id and settings.google_client_secret),
    )


@router.get("/github/login")
def github_login(next: str | None = None):
    state = secrets.token_urlsafe(32)
    return _go_and_come_back(github.build_authorize_url(state), state, next)


@router.get("/github/callback")
def github_callback(
    request: Request,
    db: DbSession,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
):
    login_failed = RedirectResponse(f"{settings.frontend_url}/login?error=github_failed")

    next_page = _expected(request, state)
    if error or not code or next_page is None:
        # Reasons only, never the code or state values.
        if error:
            reason = f"github_error:{error}"
        elif not code or not state:
            reason = "missing_code_or_state"
        elif not request.cookies.get(STATE_COOKIE):
            reason = "missing_state_cookie"
        else:
            reason = "state_mismatch"
        logger.warning("github_login_failed", extra={"context": {"reason": reason}})
        return login_failed

    try:
        github_token = github.exchange_code_for_token(code)
        profile = github.fetch_profile(github_token)
    except (httpx.HTTPError, github.GitHubError) as exc:
        detail = (
            f"{exc.request.method} {exc.request.url.path} -> {exc.response.status_code}"
            if isinstance(exc, httpx.HTTPStatusError)
            else str(exc)[:200]
        )
        logger.warning(
            "github_login_failed",
            extra={"context": {"reason": type(exc).__name__, "detail": detail}},
        )
        return login_failed

    user = service.upsert_github_user(db, profile)

    response = RedirectResponse(f"{settings.frontend_url}{next_page}", status_code=302)
    response.delete_cookie(STATE_COOKIE)
    _sign_in(db, request, response, user)
    return response


@router.get("/google/login")
def google_login(next: str | None = None):
    if not settings.google_client_id or not settings.google_client_secret:
        return RedirectResponse(f"{settings.frontend_url}/login?error=google_not_configured")
    state = secrets.token_urlsafe(32)
    params = urlencode(
        {
            "client_id": settings.google_client_id,
            "redirect_uri": settings.google_redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "prompt": "select_account",
        }
    )
    return _go_and_come_back(f"https://accounts.google.com/o/oauth2/v2/auth?{params}", state, next)


@router.get("/google/callback")
def google_callback(
    request: Request,
    db: DbSession,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
):
    login_failed = RedirectResponse(f"{settings.frontend_url}/login?error=google_failed")
    next_page = _expected(request, state)
    if (
        error
        or not code
        or next_page is None
        or not settings.google_client_id
        or not settings.google_client_secret
    ):
        return login_failed

    try:
        tok_resp = httpx.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "redirect_uri": settings.google_redirect_uri,
                "grant_type": "authorization_code",
            },
            timeout=10.0,
        )
        tok_resp.raise_for_status()
        access_tok = tok_resp.json().get("access_token")
        info_resp = httpx.get(
            "https://www.googleapis.com/oauth2/v3/userinfo",
            headers={"Authorization": f"Bearer {access_tok}"},
            timeout=10.0,
        )
        info_resp.raise_for_status()
        info = info_resp.json()
    except httpx.HTTPError:
        return login_failed

    sub = str(info.get("sub") or "")
    if not sub:
        return login_failed
    verified_email = info.get("email") if info.get("email_verified") is True else None
    user = service.upsert_external_user(
        db,
        external_id=f"google:{sub[:40]}",
        name=info.get("name"),
        email=verified_email,
        avatar_url=info.get("picture"),
    )
    response = RedirectResponse(f"{settings.frontend_url}{next_page}", status_code=302)
    response.delete_cookie(STATE_COOKIE)
    _sign_in(db, request, response, user)
    return response


def _gitlab_callback() -> str:
    return f"{settings.api_url.rstrip('/')}/auth/gitlab/callback"


@router.get("/gitlab/login")
def gitlab_login(next: str | None = None):
    if not settings.gitlab_client_id or not settings.gitlab_client_secret:
        return RedirectResponse(f"{settings.frontend_url}/login?error=gitlab_not_configured")
    # one random text does both: it belongs to this browser, and what is made of it to the code
    state = secrets.token_urlsafe(48)
    url = gitlab.authorize_url(
        callback=_gitlab_callback(),
        scope="read_user",
        state=gitlab.challenge(state),
        verifier=state,
    )
    return _go_and_come_back(url, state, next)


@router.get("/gitlab/callback")
def gitlab_callback(
    request: Request, db: DbSession, code: str | None = None, state: str | None = None
):
    login_failed = RedirectResponse(f"{settings.frontend_url}/login?error=gitlab_failed")
    verifier = (request.cookies.get(STATE_COOKIE) or "").partition("|")[0]
    if not code or not state or not secrets.compare_digest(state, gitlab.challenge(verifier)):
        return login_failed
    next_page = _expected(request, verifier)
    if next_page is None:
        return login_failed
    try:
        got = gitlab.exchange(
            grant_type="authorization_code",
            code=code,
            redirect_uri=_gitlab_callback(),
            code_verifier=verifier,
        )
        person = gitlab.client_with(lambda: str(got["access_token"])).me()
    except (CloudPilotError, KeyError) as exc:
        logger.warning("gitlab_login_failed", extra={"context": {"reason": type(exc).__name__}})
        return login_failed
    twice = person.get("two_factor_enabled")
    user = service.upsert_external_user(
        db,
        external_id=f"gitlab:{person['id']}",
        name=person.get("name") or person.get("username"),
        email=person.get("email") if person.get("confirmed_at") else None,
        avatar_url=person.get("avatar_url"),
        second_factor=twice if isinstance(twice, bool) else None,
    )
    response = RedirectResponse(f"{settings.frontend_url}{next_page}", status_code=302)
    response.delete_cookie(STATE_COOKIE)
    _sign_in(db, request, response, user)
    return response


@router.post("/email-login", response_model=TokenResponse)
def email_login(body: EmailLoginRequest, db: DbSession, request: Request, response: Response):
    """Sign in or create an account with any email/Gmail address (development/test)."""
    if settings.environment not in {"development", "test"}:
        raise HTTPException(status_code=404, detail="Not found")
    email = body.email.strip().lower()
    if "@" not in email or "." not in email.split("@", 1)[1]:
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    user = service.upsert_email_user(db, email=email, name=body.name)
    return TokenResponse(access_token=_sign_in(db, request, response, user))


@router.get("/me", response_model=Me)
def read_me(user: CurrentUser) -> Me:
    guest = user.token
    if guest is not None and guest.visit_until is not None:
        # who allowed it is nobody's business here
        about = SupportGuest(name=guest.name, team_id=guest.team_id, until=guest.visit_until)
        return Me(
            id=guest.id,
            github_user_id="support",
            name=guest.name,
            email=None,
            avatar_url=None,
            support=about,
        )
    return Me.model_validate(user)


@router.post("/dev-login", response_model=TokenResponse)
def dev_login(body: DevLoginRequest, db: DbSession, request: Request, response: Response):
    """Development only: sign in as a seeded user without GitHub. Returns the key (for
    Swagger/tools) and sets the same HttpOnly cookie as the GitHub callback (for browsers)."""
    if settings.environment != "development":
        raise HTTPException(status_code=404)
    user = service.get_user_by_github_id(db, body.github_user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return TokenResponse(access_token=_sign_in(db, request, response, user))


@router.post("/logout", status_code=204)
def logout(request: Request, db: DbSession, response: Response) -> None:
    key = request.cookies.get(ACCESS_COOKIE)
    sessions.end(db, key)
    support.leave(db, key)
    response.delete_cookie(ACCESS_COOKIE, path="/")


@router.post("/logout-everywhere", status_code=204)
def logout_everywhere(person: SignedInPerson, db: DbSession, response: Response) -> None:
    """End every session of this person, on every device, this one too. API tokens go on."""
    sessions.end_all(db, person)
    db.commit()
    response.delete_cookie(ACCESS_COOKIE, path="/")


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def close_my_account(
    person: SignedInPerson, db: DbSession, request: Request, response: Response
) -> None:
    """Remove everything that says who this person is. Refused while a team depends on them."""
    closing.close_account(db, person, request)
    response.delete_cookie(ACCESS_COOKIE, path="/")
