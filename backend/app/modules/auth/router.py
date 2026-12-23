import logging
import secrets
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse

from app.core.config import settings
from app.core.dependencies import DbSession
from app.core.security import ACCESS_COOKIE, create_access_token
from app.integrations import github
from app.modules.auth import closing, service
from app.modules.auth.dependencies import CurrentUser, SignedInPerson
from app.modules.auth.schemas import DevLoginRequest, EmailLoginRequest, TokenResponse, UserRead

logger = logging.getLogger("cloudpilot.auth")

router = APIRouter(prefix="/auth", tags=["auth"])

STATE_COOKIE = "oauth_state"


def _cookie_secure() -> bool:
    return settings.environment != "development"


@router.get("/github/login")
def github_login():
    state = secrets.token_urlsafe(32)
    response = RedirectResponse(github.build_authorize_url(state))
    response.set_cookie(
        STATE_COOKIE,
        state,
        max_age=600,
        httponly=True,
        samesite="lax",
        secure=settings.environment != "development",
    )
    return response


@router.get("/github/callback")
def github_callback(
    request: Request,
    db: DbSession,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
):
    login_failed = RedirectResponse(f"{settings.frontend_url}/login?error=github_failed")

    cookie_state = request.cookies.get(STATE_COOKIE)
    if (
        error
        or not code
        or not state
        or not cookie_state
        or not secrets.compare_digest(state, cookie_state)
    ):
        # Reasons only, never the code or state values.
        if error:
            reason = f"github_error:{error}"
        elif not code or not state:
            reason = "missing_code_or_state"
        elif not cookie_state:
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

    response = RedirectResponse(f"{settings.frontend_url}/dashboard", status_code=302)
    response.delete_cookie(STATE_COOKIE)
    response.set_cookie(
        ACCESS_COOKIE,
        create_access_token(user.id),
        max_age=settings.access_token_expire_minutes * 60,
        httponly=True,  # JavaScript cannot read it
        samesite="lax",  # not sent on cross-site POST requests (CSRF protection)
        secure=_cookie_secure(),  # HTTPS only outside development
        path="/",
    )
    return response


@router.get("/google/login")
def google_login():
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
    response = RedirectResponse(f"https://accounts.google.com/o/oauth2/v2/auth?{params}")
    response.set_cookie(
        STATE_COOKIE,
        state,
        max_age=600,
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(),
    )
    return response


@router.get("/google/callback")
def google_callback(
    request: Request,
    db: DbSession,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
):
    login_failed = RedirectResponse(f"{settings.frontend_url}/login?error=google_failed")
    cookie_state = request.cookies.get(STATE_COOKIE)
    if (
        error
        or not code
        or not state
        or not cookie_state
        or not secrets.compare_digest(state, cookie_state)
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
    response = RedirectResponse(f"{settings.frontend_url}/dashboard", status_code=302)
    response.delete_cookie(STATE_COOKIE)
    response.set_cookie(
        ACCESS_COOKIE,
        create_access_token(user.id),
        max_age=settings.access_token_expire_minutes * 60,
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(),
        path="/",
    )
    return response


@router.post("/email-login", response_model=TokenResponse)
def email_login(body: EmailLoginRequest, db: DbSession, response: Response):
    """Sign in or create an account with any email/Gmail address (development/test)."""
    if settings.environment not in {"development", "test"}:
        raise HTTPException(status_code=404, detail="Not found")
    email = body.email.strip().lower()
    if "@" not in email or "." not in email.split("@", 1)[1]:
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    user = service.upsert_email_user(db, email=email, name=body.name)
    token = create_access_token(user.id)
    response.set_cookie(
        ACCESS_COOKIE,
        token,
        max_age=settings.access_token_expire_minutes * 60,
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(),
        path="/",
    )
    return TokenResponse(access_token=token)


@router.get("/me", response_model=UserRead)
def read_me(user: CurrentUser):
    return user


@router.post("/dev-login", response_model=TokenResponse)
def dev_login(body: DevLoginRequest, db: DbSession, response: Response):
    """Development only: sign in as a seeded user without GitHub. Returns the token (for
    Swagger/tools) and sets the same HttpOnly cookie as the GitHub callback (for browsers)."""
    if settings.environment != "development":
        raise HTTPException(status_code=404)
    user = service.get_user_by_github_id(db, body.github_user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    token = create_access_token(user.id)
    response.set_cookie(
        ACCESS_COOKIE,
        token,
        max_age=settings.access_token_expire_minutes * 60,
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(),
        path="/",
    )
    return TokenResponse(access_token=token)


@router.post("/logout", status_code=204)
def logout(response: Response):
    response.delete_cookie(ACCESS_COOKIE, path="/")


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def close_my_account(
    person: SignedInPerson, db: DbSession, request: Request, response: Response
) -> None:
    """Remove everything that says who this person is. Refused while a team depends on them."""
    closing.close_account(db, person, request)
    response.delete_cookie(ACCESS_COOKIE, path="/")
