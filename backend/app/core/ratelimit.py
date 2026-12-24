"""Rate limits in PostgreSQL (ADR-031): fixed-window counters, no Redis.

- Every mutating request is counted per client IP (middleware).
- Expensive actions are also counted per team (`limit_team`, called from the services).
The client IP comes from X-Forwarded-For only when the direct peer is a trusted proxy.
"""

from __future__ import annotations

import ipaddress
import math
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.core.config import settings
from app.core.errors import RateLimited

MUTATING = frozenset({"POST", "PUT", "PATCH", "DELETE"})
# signed by GitHub and Amazon; a wrong signature is refused before anything else happens
EXEMPT_PATHS = ("/webhooks/github", "/webhooks/gitlab", "/webhooks/aws-alarms")

# per team, (limit, window seconds)
TEAM_LIMITS: dict[str, tuple[int, int]] = {
    "analysis": (30, 3600),
    "architecture": (30, 3600),
    "aws_verify": (10, 600),
    "deploy_plan": (10, 3600),
    "deploy_auto": (60, 3600),  # deployments that follow a push
    "deploy_approve": (20, 3600),
    "deploy_apply": (10, 3600),
    "deploy_destroy": (10, 3600),
    "variables": (60, 3600),
    "domain": (10, 3600),
    "pull_requests": (10, 3600),
    "invitations": (30, 3600),
}


def _is_trusted(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    listed = [part.strip() for part in settings.trusted_proxies.split(",") if part.strip()]
    return any(address in ipaddress.ip_network(part, strict=False) for part in listed)


def client_ip(request: Request) -> str:
    """The visitor's address. Every proxy adds what it saw at the end of X-Forwarded-For, so it is
    the last address there that is not one of our own; whatever stands before it was sent by the
    visitor and proves nothing."""
    peer = request.client.host if request.client else "unknown"
    seen = [part.strip() for part in request.headers.get("x-forwarded-for", "").split(",")]
    for hop in (peer, *reversed(seen)):
        try:
            address = ipaddress.ip_address(hop)
        except ValueError:
            break
        if not _is_trusted(address):
            return str(address)
    return peer


def hit(db: Session, key: str, limit: int, window_s: int, *, now: datetime | None = None) -> None:
    """Count one event; raise RateLimited once the window's limit is exceeded."""
    now = now or datetime.now(UTC)
    start_epoch = math.floor(now.timestamp() / window_s) * window_s
    window_start = datetime.fromtimestamp(start_epoch, UTC)
    count = db.execute(
        text(
            "INSERT INTO rate_limit_buckets (key, window_start, count) VALUES (:k, :w, 1) "
            "ON CONFLICT (key, window_start) DO UPDATE SET count = rate_limit_buckets.count + 1 "
            "RETURNING count"
        ),
        {"k": key[:200], "w": window_start},
    ).scalar_one()
    if count > limit:
        retry_after = max(1, int(start_epoch + window_s - now.timestamp()))
        raise RateLimited(
            f"Too many requests; try again in {retry_after} s.",
            details={"limit": limit, "window_s": window_s},
            retry_after=retry_after,
        )


def limit_team(db: Session, team_id: object, action: str) -> None:
    if not settings.rate_limit_enabled:
        return
    limit, window = TEAM_LIMITS[action]
    hit(db, f"team:{team_id}:{action}", limit, window)
    db.commit()


class IpRateLimitMiddleware(BaseHTTPMiddleware):
    """Per-IP budget for every mutating request."""

    def __init__(self, app: object, session_factory: Callable[[], Session]) -> None:
        super().__init__(app)  # type: ignore[arg-type]
        self._session_factory = session_factory

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if (
            settings.rate_limit_enabled
            and request.method in MUTATING
            and not request.url.path.startswith(EXEMPT_PATHS)
        ):
            db = self._session_factory()
            try:
                # assistants of many people come from the few addresses of whoever runs them, and
                # each key has a limit of its own there
                shared = request.url.path == "/mcp"
                most = settings.rate_limit_ip_per_minute * (10 if shared else 1)
                hit(db, f"ip{'-mcp' if shared else ''}:{client_ip(request)}", most, 60)
                db.commit()
            except RateLimited as exc:
                db.rollback()
                from app.core.errors import handle_cloudpilot_error

                return await handle_cloudpilot_error(request, exc)
            finally:
                db.close()
        return await call_next(request)
