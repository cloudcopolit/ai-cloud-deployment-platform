from __future__ import annotations

from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import settings
from app.core.one_time_secrets import API_TOKEN, SESSION

MAX_BODY_BYTES = 2_000_000  # the largest honest request is a report of an agent, with logs
CSRF_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
# Server-to-server endpoints authenticated by a signature instead of a cookie.
ORIGIN_EXEMPT_PATHS = {
    "/webhooks/github",
    "/webhooks/gitlab",
    "/webhooks/aws-alarms",
    "/pipelines/sign-in",
    # for programs; none of them looks at a cookie
    "/oauth/register",
    "/oauth/token",
    "/oauth/revoke",
    "/mcp",
}
# they prove who they are with a key or a signature of their own
ORIGIN_EXEMPT_PREFIXES = ("/agent/v1/", "/webhooks/payments/")


def _origin_from_url(candidate: str | None) -> str | None:
    if not candidate:
        return None
    parsed = urlsplit(candidate)
    if not parsed.scheme or not parsed.hostname:
        return None
    host = parsed.hostname.lower()
    if parsed.port is not None:
        host = f"{host}:{parsed.port}"
    return f"{parsed.scheme.lower()}://{host}"


def _has_a_key_of_ours(raw_value: str | None) -> bool:
    if not raw_value or not raw_value.lower().startswith("bearer "):
        return False
    token = raw_value.split(None, 1)[1].strip()
    # checked when the route runs, which then does not look at the cookie
    return token.startswith((f"{API_TOKEN}_", f"{SESSION}_"))


def _is_allowed_reference(candidate: str | None, allowed: str) -> bool:
    return _origin_from_url(candidate) == _origin_from_url(allowed)


def _apply_security_headers(response):
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault(
        "Permissions-Policy",
        "geolocation=(), microphone=(), camera=()",
    )
    response.headers.setdefault("Cache-Control", "no-store")
    # browsers ignore it over plain HTTP, so local development is unaffected
    response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return response


class OriginSecurityMiddleware(BaseHTTPMiddleware):
    """Changes only from our own pages. With ``only_origin`` (the operations console) there is
    neither a signed address nor a token that makes up for a foreign origin."""

    def __init__(self, app: ASGIApp, only_origin: str | None = None) -> None:
        super().__init__(app)
        self._only_origin = only_origin

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        exempt = path in ORIGIN_EXEMPT_PATHS or path.startswith(ORIGIN_EXEMPT_PREFIXES)
        signed = exempt and self._only_origin is None
        if request.method in CSRF_METHODS and not signed:
            if self._only_origin is None and _has_a_key_of_ours(
                request.headers.get("Authorization")
            ):
                response = await call_next(request)
                return _apply_security_headers(response)

            origin = request.headers.get("Origin")
            referer = request.headers.get("Referer")
            page = self._only_origin or settings.frontend_url
            allowed_origin = _origin_from_url(page)

            if origin is not None:
                if _origin_from_url(origin) != allowed_origin:
                    response = JSONResponse(
                        status_code=403,
                        content={
                            "error": {
                                "code": "INVALID_ORIGIN",
                                "message": "Origin is not allowed for this request.",
                                "details": {"origin": origin},
                            }
                        },
                    )
                    return _apply_security_headers(response)
            elif not _is_allowed_reference(referer, allowed_origin or page):
                response = JSONResponse(
                    status_code=403,
                    content={
                        "error": {
                            "code": "INVALID_ORIGIN",
                            "message": "Origin or Referer is required for state-changing requests.",
                            "details": {"origin": origin, "referer": referer},
                        }
                    },
                )
                return _apply_security_headers(response)

        response = await call_next(request)
        return _apply_security_headers(response)


class BodyLimitMiddleware:
    """No request may fill the memory of a process, whatever it says about its own size."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        declared = dict(scope["headers"]).get(b"content-length", b"0")
        if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
            error = {"code": "TOO_LARGE", "message": "The request is too large.", "details": {}}
            await JSONResponse({"error": error}, status_code=413)(scope, receive, send)
            return
        seen = 0

        async def counted() -> Message:
            nonlocal seen
            message = await receive()
            seen += len(message.get("body", b""))
            if seen > MAX_BODY_BYTES:
                raise HTTPException(status_code=413, detail="The request is too large.")
            return message

        await self.app(scope, counted, send)
