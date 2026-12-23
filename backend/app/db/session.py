from collections.abc import AsyncIterator

import anyio
from anyio import to_thread
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.errors import ServiceUnavailable

# the extra connections are for work outside a request's session, such as counting rate limits
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=settings.database_pool_size,
    max_overflow=5,
    pool_timeout=settings.database_wait_s,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

_slots = anyio.CapacityLimiter(settings.database_pool_size)
_closing = anyio.CapacityLimiter(settings.database_pool_size)


async def get_db() -> AsyncIterator[Session]:
    """Gives each request its own session and always closes it.

    Never more requests than connections: a request keeps its connection while it waits for a
    thread, so without this limit every thread can end up waiting for a connection that only a
    waiting request can give back, and the whole process stands still. Closing has threads of its
    own for the same reason."""
    request = object()
    try:
        with anyio.fail_after(settings.database_wait_s):
            await _slots.acquire_on_behalf_of(request)
    except TimeoutError:
        raise ServiceUnavailable("CloudPilot is busy. Try again in a moment.") from None
    try:
        db = SessionLocal()
        try:
            yield db
        finally:
            with anyio.CancelScope(shield=True):  # also when the browser has gone away
                await to_thread.run_sync(db.close, limiter=_closing)
    finally:
        _slots.release_on_behalf_of(request)
