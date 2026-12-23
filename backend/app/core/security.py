"""The cookie of a session; what it stands for is in app.modules.auth.sessions."""

from fastapi import Response

from app.core.config import settings

ACCESS_COOKIE = "access_token"
# sent by pages that refresh themselves: this request does not keep a session alive
BACKGROUND_HEADER = "X-Background"


def cookie_secure() -> bool:
    return settings.environment != "development"


def set_access_cookie(response: Response, key: str, max_age: int) -> None:
    response.set_cookie(
        ACCESS_COOKIE,
        key,
        max_age=max_age,  # when it really ends, the server decides
        httponly=True,  # JavaScript cannot read it
        samesite="lax",  # not sent on cross-site POST requests (CSRF protection)
        secure=cookie_secure(),  # HTTPS only outside development
        path="/",
    )
