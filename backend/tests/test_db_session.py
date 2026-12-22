"""Many requests at once wait for a connection; they never lock each other out."""

from __future__ import annotations

import time
from collections.abc import Iterator

import anyio
import httpx
import pytest
from fastapi import Depends, FastAPI
from sqlalchemy import text

from app.core.config import settings
from app.core.dependencies import DbSession
from app.core.errors import CloudPilotError, handle_cloudpilot_error
from app.db import session as sessions

CROWD = settings.database_pool_size * 6  # more than the 40 threads Starlette has


def slow_app(seconds: float) -> FastAPI:
    app = FastAPI()
    app.add_exception_handler(CloudPilotError, handle_cloudpilot_error)

    def user(db: DbSession) -> int:
        """Takes the connection in one thread; the endpoint then needs another one."""
        return db.execute(text("SELECT 1")).scalar_one()

    @app.get("/")
    def endpoint(db: DbSession, _: int = Depends(user)) -> dict[str, int]:
        time.sleep(seconds)
        return {"value": db.execute(text("SELECT 2")).scalar_one()}

    return app


async def crowd(app: FastAPI, size: int) -> list[int]:
    codes: list[int] = []
    transport = httpx.ASGITransport(app=app)

    async def visit(client: httpx.AsyncClient) -> None:
        codes.append((await client.get("/")).status_code)

    async with (
        httpx.AsyncClient(transport=transport, base_url="http://test", timeout=30) as client,
        anyio.create_task_group() as tasks,
    ):
        for _ in range(size):
            tasks.start_soon(visit, client)
    return codes


@pytest.fixture(autouse=True)
def _own_slots(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(sessions, "_slots", anyio.CapacityLimiter(settings.database_pool_size))
    yield
    assert sessions.engine.pool.checkedout() == 0  # type: ignore[attr-defined]


def test_a_crowd_is_served_without_a_standstill() -> None:
    started = time.monotonic()
    codes = anyio.run(crowd, slow_app(0.01), CROWD)
    assert codes == [200] * CROWD
    assert time.monotonic() - started < settings.database_wait_s


def test_a_request_that_waits_too_long_is_told_so(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sessions, "_slots", anyio.CapacityLimiter(1))
    monkeypatch.setattr(settings, "database_wait_s", 0.05)
    codes = anyio.run(crowd, slow_app(0.3), 3)
    assert sorted(codes) == [200, 503, 503]
