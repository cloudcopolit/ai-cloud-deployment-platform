from datetime import UTC, datetime
from typing import Annotated
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import Depends, Header, Request

from app.core.config import settings
from app.core.dependencies import DbSession
from app.core.errors import Unauthorized
from app.core.ratelimit import client_ip
from app.models import Server
from app.servers import signing

Short = Annotated[str, Header(max_length=200)]


async def _raw_body(request: Request) -> bytes:
    return await request.body()


def get_server(
    request: Request,
    body: Annotated[bytes, Depends(_raw_body)],
    db: DbSession,
    x_cloudpilot_server: Short = "",
    x_cloudpilot_time: Short = "",
    x_cloudpilot_signature: Short = "",
) -> Server:
    """The server whose key signed this request, just now and for this address and body."""
    refused = Unauthorized("This request is not from a server CloudPilot knows.")
    try:
        server = db.get(Server, UUID(x_cloudpilot_server))
    except ValueError:
        raise refused from None
    if server is None or server.status != "ACTIVE" or server.public_key is None:
        raise refused
    # what the server signed: the path it asked for, which a proxy in front may have shortened
    path = urlsplit(settings.api_url).path.rstrip("/") + request.url.path
    target = path + (f"?{request.url.query}" if request.url.query else "")
    if not signing.is_from(
        server.public_key,
        x_cloudpilot_signature,
        method=request.method,
        target=target,
        at=x_cloudpilot_time,
        body=body,
    ):
        raise refused
    server.last_seen_at = datetime.now(UTC)
    server.seen_address = client_ip(request)
    return server


CurrentServer = Annotated[Server, Depends(get_server)]
