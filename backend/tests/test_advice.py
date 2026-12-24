"""Advice from a week of numbers: what the rules say, and the way to a plan."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import Deployment, TeamMember
from app.modules.advice.rules import Advice, advise
from app.modules.environments.schemas import ServiceEstimate
from app.modules.environments.settings import EnvironmentSettings, merged
from app.modules.observe.schemas import Metrics, Series
from tests.deploy_world import World, build_world
from tests.factories import headers_for, make_environment, make_user
from tests.fakes import FakeGitHub

NOW = datetime(2027, 1, 10, tzinfo=UTC)
HOUR = timedelta(hours=1)


def series(name: str, of: str, *values: float, hours: int = 168) -> Series:
    """The values again and again, one for each hour."""
    points = [(NOW + HOUR * n, values[n % len(values)]) for n in range(hours)]
    units = {"requests": "per_minute", "storage_free": "megabytes"}
    return Series.model_validate(
        {"name": name, "of": of, "unit": units.get(name, "percent"), "points": points}
    )


def settings(size: str = "development", **changes: Any) -> EnvironmentSettings:
    return merged(size, {}, changes)  # type: ignore[arg-type]


def advice(*found: Series, of: EnvironmentSettings | None = None, **more: Any) -> list[Advice]:
    now = of or settings()
    workers = more.pop("services", {"api": False})
    given = {
        "services": [
            ServiceEstimate(name=n, worker=w, size=now.size_of(n, worker=w))
            for n, w in workers.items()
        ],
        "has_database": True,
        "production": False,
        "billed": True,
        "sleeps": False,
        **more,
    }
    return advise(Metrics(step_s=3600, series=list(found)), now, **given)


def keys(found: list[Advice]) -> list[str]:
    return [one.key for one in found]


def wanted(one: Advice) -> list[tuple[str, str]]:
    return [(change.setting, change.to) for change in one.changes]


# ───────────────────────── the rules ─────────────────────────
def test_nothing_to_say_about_an_ordinary_week() -> None:
    assert advice(series("cpu", "api", 30, 45), series("memory", "api", 50, 60)) == []
    assert advice() == []


def test_two_days_are_not_enough() -> None:
    few = [series("cpu", "api", 95, hours=48), series("memory", "api", 95, hours=48)]
    assert advice(*few) == []


def test_memory_that_is_nearly_full_comes_first() -> None:
    of = settings(cpu=256, memory=512)
    [one] = advice(series("cpu", "api", 90), series("memory", "api", 85, 92), of=of)
    assert (one.key, wanted(one)) == ("api-memory", [("memory", "1024")])
    assert "its memory was at most 92% used" in one.why
    # the largest memory of this processor needs a larger processor
    of = settings(cpu=256, memory=2048)
    [one] = advice(series("cpu", "api", 5), series("memory", "api", 85), of=of)
    assert wanted(one) == [("cpu", "512"), ("memory", "3072")]
    of = settings(cpu=2048, memory=16384)
    assert advice(series("cpu", "api", 5), series("memory", "api", 85), of=of) == []


def test_a_busy_processor() -> None:
    busy = [series("cpu", "api", 75, 88), series("memory", "api", 40)]
    [one] = advice(*busy, of=settings(cpu=256, memory=512, min_tasks=1, max_tasks=1))
    assert wanted(one) == [("cpu", "512"), ("memory", "1024")]
    # one that may have copies gets more of them
    [one] = advice(*busy, of=settings(min_tasks=1, max_tasks=4))
    assert wanted(one) == [("copies_max", "6")]
    # a worker does not: nothing shares its load by itself
    [one] = advice(*busy, of=settings(cpu=256, memory=512, max_tasks=4), services={"api": True})
    assert one.key == "api-cpu"


def test_what_is_much_too_large() -> None:
    of = settings(cpu=1024, memory=4096)
    idle = [series("cpu", "api", 3, 9), series("memory", "api", 12, 15)]
    [one] = advice(*idle, of=of)
    assert (one.kind, wanted(one)) == ("smaller", [("cpu", "256"), ("memory", "1024")])
    # one peak in a week is enough to keep the size
    peak = [series("cpu", "api", *[3] * 100, 60), series("memory", "api", 60)]
    assert advice(*peak, of=of) == []
    # on a server of one's own a smaller limit saves nothing
    assert advice(*idle, of=of, billed=False) == []


def test_the_database() -> None:
    of = settings(database={"instance_class": "db.t4g.small"})
    [one] = advice(series("cpu", "database", 80), of=of)
    assert wanted(one) == [("database_size", "db.t4g.medium")]
    [one] = advice(series("cpu", "database", 4, 9), of=of)
    assert wanted(one) == [("database_size", "db.t4g.micro")]
    assert "less memory too" in one.why
    assert advice(series("cpu", "database", 4, 9), of=of, production=True) == []
    assert advice(series("cpu", "database", 80), of=of, has_database=False) == []


def test_storage_that_may_not_grow() -> None:
    fixed = settings(database={"storage_gb": 20, "max_storage_gb": 20})
    [one] = advice(series("storage_free", "database", 3000), of=fixed)
    assert wanted(one) == [("database_storage_max_gb", "30")]
    assert "3 GB of 20 are free" in one.why
    grows = settings(database={"storage_gb": 20, "max_storage_gb": 100})
    assert advice(series("storage_free", "database", 3000), of=grows) == []
    assert advice(series("storage_free", "database", 9000), of=fixed) == []


def test_nobody_there_at_night() -> None:
    quiet = series("requests", "site", *[4.0] * 8, *[0.0] * 16)
    [one] = advice(quiet)
    assert (one.kind, one.changes) == ("hours", [])
    assert "67% of the hours" in one.why
    assert advice(quiet, sleeps=True) == []
    assert advice(quiet, production=True) == []
    assert advice(quiet, billed=False) == []
    assert advice(series("requests", "site", 4.0, 1.0)) == []
    # an hour without a visit can be missing altogether
    seen = series("requests", "site", 4.0)
    seen.points = [point for n, point in enumerate(seen.points) if n % 4 == 0]
    assert keys(advice(seen)) == ["hours"]


def test_the_urgent_comes_first() -> None:
    found = advice(
        series("requests", "site", 1.0, 0.0, 0.0),
        series("cpu", "api", 3),
        series("memory", "api", 5),
        series("cpu", "database", 90),
        of=settings(cpu=1024, memory=4096),
    )
    assert [one.kind for one in found] == ["larger", "hours", "smaller"]


# ───────────────────────── the way to a plan ─────────────────────────
@pytest.fixture
def world(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> World:
    return build_world(client, db_session, fake_github, monkeypatch)


def test_from_a_week_of_numbers_to_a_plan(world: World) -> None:
    larger = {"cpu": 1024, "memory": 4096, "monthly_budget_usd": 500}
    world.environment.settings = {**world.environment.settings, **larger}
    world.db.commit()
    released = world.release()
    live = world.db.get_one(Deployment, uuid.UUID(released["id"]))
    live.outputs = {**(live.outputs or {}), "distribution_id": "E1"}
    world.db.commit()
    start = datetime.now(UTC) - timedelta(days=7)
    path = f"/environments/{world.environment.id}/advice"
    nothing = world.post(path)
    assert (nothing["state"], nothing["enough"], nothing["advice"]) == ("DONE", False, [])

    for name, value in (("CPUUtilization", 4.0), ("MemoryUtilization", 10.0)):
        world.aws.numbers[name] = [(start + HOUR * n, value) for n in range(168)]
    world.aws.numbers["Requests"] = [(start + HOUR * n * 12, 60.0) for n in range(14)]
    read = world.post(path)
    assert (read["enough"], read["days"]) == (True, 7.0)
    found = {one["kind"]: one for one in read["advice"]}
    assert found["hours"]["monthly_after"] < found["hours"]["monthly_before"]
    smaller = found["smaller"]
    assert smaller["monthly_after"] < smaller["monthly_before"]
    assert [(c["setting"], c["before"], c["after"]) for c in smaller["changes"]] == [
        ("Processor of one copy", "1 vCPU", "0.25 vCPU"),
        ("Memory of one copy", "4 GB", "1 GB"),
    ]
    used = world.post(f"{path}/use", {"changes": smaller["wanted"]}, 201)
    plan = world.get(f"/deployments/{used['deployment_id']}")
    assert (plan["status"], plan["id"] != released["id"]) == ("QUEUED", True)
    world.db.expire_all()
    assert world.environment.settings["cpu"] == 256
    # it is under way now, and the page says so
    again = world.post(path)["advice"]
    assert {one["not_possible"] is None for one in again if one["kind"] == "smaller"} <= {False}


def test_who_reads_and_who_uses_it(world: World) -> None:
    world.release()
    viewer = make_user(world.db, "Viewer")
    world.db.add(TeamMember(team_id=world.team.id, user_id=viewer.id, role="VIEWER"))
    world.db.commit()
    path = f"/environments/{world.environment.id}/advice"
    headers = headers_for(viewer)
    assert world.client.post(path, json={}, headers=headers).status_code == 200
    body = {"changes": [{"setting": "cpu", "to": "512"}]}
    assert world.client.post(f"{path}/use", json=body, headers=headers).status_code == 403
    copy = make_environment(
        world.db,
        world.project,
        world.account,
        name="pr-1",
        preview_of_id=world.environment.id,
        preview={"number": 1},
        expires_at=datetime.now(UTC),
    )
    world.post(f"/environments/{copy.id}/advice", {}, 409)
    world.post(f"/environments/{copy.id}/advice/use", body, 400)
    world.post(f"/environments/{uuid.uuid4()}/advice", {}, 404)
