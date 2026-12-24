"""Working hours: the arithmetic of the clock, and stopping and starting by it."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.alerts import site, state
from app.deploy import power, runner
from app.deploy.verify import HealthResult
from app.models import Alert, Deployment, Environment, SiteCheck, TeamMember
from app.modules.hours import clock
from app.modules.hours import service as hours
from app.modules.hours.schemas import WorkingHours
from tests.deploy_world import World, build_world
from tests.factories import headers_for, make_user
from tests.fakes import FakeGitHub
from tests.server_world import join_server, use_keys

CAIRO = WorkingHours(
    on=True, timezone="Africa/Cairo", days=[7, 1, 2, 3, 4], start="09:00", end="18:30"
)


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


# ───────────────────────── the clock ─────────────────────────
@pytest.mark.parametrize(
    ("when", "runs", "changes"),
    [
        ("2026-12-23T06:59", False, "2026-12-23T07:00"),  # Wednesday, 08:59 in Cairo
        ("2026-12-23T07:00", True, "2026-12-23T16:30"),
        ("2026-12-23T16:30", False, "2026-12-24T07:00"),
        ("2026-12-24T20:00", False, "2026-12-27T07:00"),  # Friday and Saturday are free
        # Egypt moves its clock in April: the same time on the wall is another one in UTC
        ("2026-04-23T17:00", False, "2026-04-26T06:00"),
    ],
)
def test_the_hours_follow_the_people(when: str, runs: bool, changes: str) -> None:
    assert clock.is_open(CAIRO, at(when)) is runs
    assert clock.next_change(CAIRO, at(when)) == at(changes)


def test_without_a_rule_it_always_runs() -> None:
    off = WorkingHours()
    assert clock.is_open(off, at("2026-12-25T03:00"))
    assert clock.next_change(off, at("2026-12-25T03:00")) is None
    assert round(clock.share_asleep(CAIRO), 3) == round(1 - 9.5 * 5 / 168, 3)


@pytest.mark.parametrize(
    "wrong",
    [
        {"timezone": "Cairo"},
        {"timezone": "../etc/passwd"},
        {"days": []},
        {"days": [0, 1]},
        {"start": "18:00", "end": "08:00"},
        {"start": "8:00"},
    ],
)
def test_a_rule_that_makes_no_sense(world: World, wrong: dict[str, Any]) -> None:
    rule(world, 422, **wrong)


# ───────────────────────── the rule ─────────────────────────
@pytest.fixture
def world(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> World:
    use_keys(monkeypatch)
    monkeypatch.setattr(power.time, "sleep", lambda _: None)
    return build_world(client, db_session, fake_github, monkeypatch)


def rule(world: World, status: int = 200, **values: Any) -> Any:
    body = {"on": True, "timezone": "Africa/Cairo"} | values
    where = f"/environments/{world.environment.id}/hours"
    answer = world.client.put(where, json=body, headers=world.h)
    assert answer.status_code == status, answer.text
    return answer.json()


def seen(world: World) -> Any:
    return world.get(f"/environments/{world.environment.id}/hours")


def test_it_is_off_and_an_admin_turns_it_on(world: World) -> None:
    found = seen(world)
    assert (found["rule"]["on"], found["power"], found["next_change"]) == (False, "ON", None)
    where = f"/environments/{world.environment.id}"
    body = {"on": True, "start": "09:00", "end": "17:00"}
    would = world.post(f"{where}/hours/estimate", body)
    assert 5 < would["saves_usd"] < 25
    less = world.post(f"{where}/hours/estimate", body | {"database": False})
    assert less["saves_usd"] < would["saves_usd"]
    assert seen(world)["rule"]["on"] is False

    member = make_user(world.db, "Member")
    world.db.add(TeamMember(team_id=world.team.id, user_id=member.id, role="DEVELOPER"))
    world.db.commit()
    h = headers_for(member)
    assert world.client.put(f"{where}/hours", json=body, headers=h).status_code == 403
    assert world.client.post(f"{where}/awake", json={}, headers=h).status_code == 409
    assert rule(world)["next_change"] is not None
    late = world.client.post(f"{where}/awake", json={"hours": 5}, headers=h).json()
    assert late["awake_until"] is not None
    assert world.client.delete(f"{where}/awake", headers=h).json()["awake_until"] is None


def test_a_server_of_the_customer_is_never_stopped(world: World) -> None:
    vps = join_server(world)
    where = f"/environments/{vps.environment_id}/hours"
    assert world.get(where)["possible"] is False
    refused = world.client.put(where, json={"on": True}, headers=world.h)
    assert refused.status_code == 400


# ───────────────────────── stopping and starting ─────────────────────────
def clock_says(monkeypatch: pytest.MonkeyPatch, runs: bool) -> None:
    monkeypatch.setattr(hours.clock, "is_open", lambda *_: runs)


def tick(world: World) -> bool:
    world.db.query(Environment).update({"power_next_at": None})
    world.db.commit()
    return power.step(world.db)


def with_database(world: World, state: str = "available") -> None:
    row = world.db.scalar(select(Deployment).where(Deployment.status == "SUCCESS"))
    assert row is not None
    row.outputs = (row.outputs or {}) | {"database_identifier": "cp-x"}
    for service in row.outputs["services"].values():
        service["max_tasks"] = 3
    world.aws.databases["cp-x"] = state
    world.db.commit()


def test_it_sleeps_and_wakes_by_the_clock(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.release()
    with_database(world, "backing-up")
    assert tick(world) is False  # no rule, nothing to do
    rule(world)
    clock_says(monkeypatch, False)
    world.aws.sessions.clear()
    assert tick(world)
    # its copies are gone at once; the database cannot be stopped while a backup runs
    assert world.aws.service["desiredCount"] == 0
    assert list(world.aws.suspended.values()) == [True]
    assert seen(world)["power"] == "STOPPING"
    assert '"rds:StopDBInstance"' in world.aws.sessions[0]["Policy"]
    world.aws.databases["cp-x"] = "available"
    assert tick(world)
    assert (seen(world)["error"], seen(world)["power"]) == (None, "OFF")
    assert world.aws.databases["cp-x"] == "stopping"
    assert tick(world) is False
    [row] = world.get("/overview")["environments"]
    assert row["health"]["state"] == "asleep"

    clock_says(monkeypatch, True)
    world.aws.databases["cp-x"] = "stopped"
    assert tick(world)
    assert (seen(world)["power"], world.aws.databases["cp-x"]) == ("STARTING", "starting")
    assert world.aws.service["desiredCount"] == 0  # not before it can reach its database
    assert tick(world)
    world.aws.databases["cp-x"] = "available"
    assert tick(world)
    assert world.aws.service["desiredCount"] == 1
    assert list(world.aws.suspended.values()) == [False]
    assert seen(world)["power"] == "ON"
    assert tick(world) is False


def test_somebody_works_late(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.release()
    rule(world)
    clock_says(monkeypatch, False)
    assert tick(world)
    assert seen(world)["power"] == "OFF"
    late = world.post(f"/environments/{world.environment.id}/awake", {"hours": 2})
    assert late["next_change"] == late["awake_until"]
    assert tick(world)
    assert seen(world)["power"] == "ON"
    # turning the rule off starts whatever sleeps
    world.client.delete(f"/environments/{world.environment.id}/awake", headers=world.h)
    assert tick(world)
    clock_says(monkeypatch, True)
    rule(world, on=False)
    assert tick(world)
    assert seen(world)["power"] == "ON"


def test_a_deployment_is_not_interrupted_and_wakes_what_sleeps(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.release()
    with_database(world)
    rule(world)
    clock_says(monkeypatch, False)
    created = world.deploy()
    assert tick(world)
    assert world.aws.service["desiredCount"] == 1
    world.run("plan")
    tick(world)
    tick(world)
    assert seen(world)["power"] == "OFF"

    world.aws.databases["cp-x"] = "stopped"
    world.approve(created["id"])

    def comes_up(_: float) -> None:
        world.aws.databases["cp-x"] = "available"

    monkeypatch.setattr(power.time, "sleep", comes_up)
    assert world.run("apply") == "VERIFY_QUEUED"
    assert world.run("verify") == "SUCCESS"
    now = seen(world)
    assert now["power"] == "ON"
    assert datetime.fromisoformat(now["awake_until"]) > hours.now() + timedelta(minutes=100)
    assert tick(world) is False


def test_a_database_that_does_not_come_back(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.release()
    with_database(world, "stopped")
    rule(world)
    created = world.deploy()
    world.run("plan")
    world.environment.power = "OFF"
    world.db.commit()
    wait = power.wake_for
    monkeypatch.setattr(runner.power, "wake_for", lambda *a: wait(*a, timeout_s=-1))
    world.approve(created["id"])
    assert world.run("apply") == "FAILED"
    failed = world.get(f"/deployments/{created['id']}")
    assert failed["error_code"] == "ENVIRONMENT_ASLEEP"

    # by the clock it tries for half an hour, and says so
    world.environment.power_since = power.now() - timedelta(minutes=31)
    world.db.commit()
    assert tick(world)
    now = seen(world)
    assert now["power"] == "ON"
    assert "tried for half an hour" in now["error"]


def test_when_aws_refuses_it_tries_again_later(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.release()
    rule(world)
    clock_says(monkeypatch, False)
    world.aws.fail["ecs:UpdateService"] = "AccessDeniedException"
    assert tick(world)
    now = seen(world)
    assert (now["power"], now["error"]) == ("ON", "AWS refused it: AccessDeniedException.")
    assert power.step(world.db) is False


def test_destroying_what_sleeps_starts_its_database(world: World) -> None:
    world.release()
    with_database(world, "available")
    rule(world)
    world.environment.power = "OFF"
    world.db.commit()
    world.post(f"/environments/{world.environment.id}/destroy", {"confirm": "dev"})
    assert world.run("destroy") == "DESTROYED"
    assert seen(world)["power"] == "ON"


def test_an_environment_without_a_release_is_left_alone(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    rule(world)
    clock_says(monkeypatch, False)
    assert tick(world)
    assert not world.aws.called("ecs:UpdateService")
    assert power.step(world.db) is False


def test_nobody_is_woken_for_what_sleeps(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.release()
    body = {"settings": {"alerts": {"site": True, "resources": False}}}
    world.client.patch(f"/environments/{world.environment.id}", json=body, headers=world.h)
    state.note(world.db, world.environment, "SITE_DOWN", "site", wrong=True)
    world.db.commit()
    rule(world)
    clock_says(monkeypatch, False)
    assert tick(world)
    assert world.db.scalar(select(Alert.status)) == "CLOSED"
    looked: list[str] = []

    def look(url: str, _: bool) -> HealthResult:
        looked.append(url)
        return HealthResult(False, url, 1, 503, 1)

    world.db.query(SiteCheck).update({"next_at": hours.now() - timedelta(minutes=1)})
    world.db.commit()
    assert site.check(world.db, look) == 0
    assert looked == []


def test_the_loop_survives_a_mistake(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    def breaks(_: Session) -> bool:
        raise RuntimeError("boom")

    monkeypatch.setattr(runner.power, "step", breaks)
    assert runner._keep_hours(world.db) is False
    assert uuid.UUID(str(world.environment.id))
