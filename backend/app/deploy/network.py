"""CloudPilot's own public addresses: health checks of private environments come from them."""

from __future__ import annotations

import time

import httpx

from app.core.config import settings
from app.core.errors import UpstreamError

_cache: tuple[float, str] | None = None


def detected_ip() -> str:
    """This server's public IP. Cached for five minutes."""
    global _cache
    if _cache and time.monotonic() - _cache[0] < 300:
        return _cache[1]
    try:
        ip = httpx.get("https://checkip.amazonaws.com", timeout=5).text.strip()
    except httpx.HTTPError as exc:
        raise UpstreamError("Could not detect the public IP (checkip.amazonaws.com).") from exc
    _cache = (time.monotonic(), ip)
    return ip


def platform_cidrs() -> list[str]:
    configured = [c.strip() for c in settings.platform_egress_cidrs.split(",") if c.strip()]
    return configured or [f"{detected_ip()}/32"]
