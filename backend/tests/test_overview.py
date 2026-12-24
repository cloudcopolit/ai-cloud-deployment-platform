"""The first page: what waits, what needs a look, and how each environment is doing."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, update
from sqlalchemy.orm import Session

from app.models import Alert, Environment, Server, SiteCheck
from tests.deploy_world import FakeWorkspace, World, build_world
from tests.factories import headers_for, make_environment, make_user
from tests.fakes import FakeGitHub
from tests.server_world import join_server, use_keys


@pytest.fixture
def world(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> World:
    use_keys(monkeypatch)
    return build_world(client, db_session, fake_github, monkeypatch)


def only(world: World) -> Any:
    (row,) = world.get("/overview")["environments"]
    return row


def test_an_environment_from_nothing_to_running(world: World) -> None:
    row = only(world)
    assert (row["health"]["state"], row["release"], row["monthly_usd"]) == (
        "nothing_runs",
        None,
        None,
    )
    created = world.deploy()
    world.run("source")
    world.run("plan")
    now = world.get("/overview")
    (plan,) = now["waiting"]
    assert (plan["id"], plan["your_decision"]) == (created["id"], "allowed")
    assert plan["plan_summary"]["resources"]
    assert now["environments"][0]["open_deployment_status"] == "AWAITING_APPROVAL"
    world.approve(created["id"])
    world.run("apply")
    world.run("verify")
    row = only(world)
    assert row["release"]["by"] == {
        "kind": "person",
        "name": world.owner.name,
        "token": None,
        "you": True,
    }
    assert row["monthly_usd"] > 0
    # nobody looks from outside, so nobody says that it is healthy
    assert row["health"]["state"] == "unwatched"
    assert world.get("/overview")["recent"][0]["id"] == created["id"]


def test_what_was_removed_is_not_called_never_released(world: World) -> None:
    world.release()
    name = {"confirm": world.environment.name}
    world.post(f"/environments/{world.environment.id}/destroy", name)
    assert world.run("destroy") == "DESTROYED"
    row = only(world)
    assert (row["release"], row["health"]["state"]) == (None, "nothing_runs")
    assert row["removed_at"] is not None


def test_health_is_what_somebody_saw(world: World) -> None:
    world.release()
    db, id_, now = world.db, world.environment.id, datetime.now(UTC)
    db.add(SiteCheck(environment_id=id_, checked_at=now, streak=1, result="HTTP 200 in 9 ms"))
    db.commit()
    assert only(world)["health"]["state"] == "healthy"
    db.execute(update(SiteCheck).values(streak=-1, result="HTTP 502"))
    assert only(world)["health"]["state"] == "unwatched"
    db.add(Alert(environment_id=id_, kind="CPU_HIGH", subject="web", message="busy"))
    db.commit()
    assert only(world)["health"]["state"] == "unwatched"
    db.add(Alert(environment_id=id_, kind="SITE_DOWN", subject="site", message="down"))
    db.commit()
    row = only(world)
    assert (row["health"]["state"], row["open_alerts"]) == ("failing", 2)
    assert row["health"]["since"]
    texts = {item["text"] for item in world.get("/overview")["attention"]}
    assert texts == {"busy", "down"}


def test_a_failed_deployment_and_a_silent_server_need_a_look(world: World) -> None:
    vps = join_server(world)
    vps.release()
    world.db.execute(update(Server).values(last_seen_at=datetime.now(UTC) - timedelta(hours=1)))
    world.db.commit()
    created = world.deploy()
    world.run("source")
    world.run("plan")
    world.approve(created["id"])
    FakeWorkspace.fail = "apply"
    world.run("apply")
    found = {item["kind"]: item for item in world.get("/overview")["attention"]}
    assert set(found) == {"silent", "failed"}
    assert found["failed"]["deployment_id"] == created["id"]
    assert "vps" in found["silent"]["text"]


def test_who_may_decide(world: World) -> None:
    world.client.patch(
        f"/environments/{world.environment.id}", json={"four_eyes": True}, headers=world.h
    )
    created = world.deploy()
    world.run("source")
    world.run("plan")
    assert world.get("/overview")["waiting"][0]["your_decision"] == "second_person"
    assert world.get(f"/deployments/{created['id']}")["your_decision"] == "second_person"


def test_others_see_nothing_of_it(world: World) -> None:
    world.release()
    other = world.client.get("/overview", headers=headers_for(make_user(world.db, "Out"))).json()
    assert other == {"waiting": [], "attention": [], "environments": [], "recent": []}


def test_more_environments_do_not_mean_more_queries(world: World) -> None:
    def queries() -> int:
        count = 0

        def one(*_: object) -> None:
            nonlocal count
            count += 1

        engine = world.db.get_bind()
        event.listen(engine, "before_cursor_execute", one)
        world.get("/overview")
        event.remove(engine, "before_cursor_execute", one)
        return count

    before = queries()
    for n in range(6):
        made = make_environment(world.db, world.project, world.account, name=f"env-{n}")
        assert isinstance(made, Environment)
    assert queries() == before


def test_what_each_part_of_cloudpilot_did(world: World, db_session: Session) -> None:
    def crew(headers: dict[str, str]) -> dict[str, tuple[int, bool]]:
        answer = world.client.get("/overview/crew", headers=headers).json()
        return {member["key"]: (member["done"], member["last_at"] is None) for member in answer}

    before = crew(world.h)
    world.release()
    after = crew(world.h)
    assert before["TERRAFORM"] == (0, True)
    for key in ("TERRAFORM", "REVIEW", "BUILD", "DEPLOYMENT"):
        assert after[key] == (1, False), key
    assert after["SERVER"] == after["DELIVERY"] == after["WATCH"] == (0, True)
    assert after["ANALYSIS"][0] >= 1
    # somebody else sees nothing of it
    assert {done for done, _ in crew(headers_for(make_user(db_session))).values()} == {0}
