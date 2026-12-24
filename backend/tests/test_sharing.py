"""Environments that live in the network of another one (ADR-092)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.deploy import policy, sharing
from app.models import Deployment, Environment, NetworkGuest
from tests.deploy_world import World, build_world, change, plan_for
from tests.factories import make_environment
from tests.fakes import FakeGitHub


@pytest.fixture
def world(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> World:
    return build_world(client, db_session, fake_github, monkeypatch)


def another(world: World, name: str, **values: Any) -> Environment:
    return make_environment(world.db, world.project, world.account, name=name, **values)


def variables(world: World, deployment: dict[str, Any]) -> dict[str, Any]:
    config = world.db.get_one(Deployment, deployment["id"]).config
    assert config is not None
    found: dict[str, Any] = config["variables"]
    return found


def into(world: World, environment: Environment) -> dict[str, Any]:
    made: dict[str, Any] = world.release(environment_id=str(environment.id))
    return made


def test_the_second_one_moves_in_with_the_first(world: World) -> None:
    first = world.release()
    assert variables(world, first)["doors"] == sharing.DOORS
    assert variables(world, first)["inside"] is None
    alone = world.post(f"/environments/{world.environment.id}/estimate", {"settings": {}})

    qa = another(world, "qa")
    before = world.post(f"/environments/{qa.id}/estimate", {"settings": {}})
    name = f"{world.project.name} / dev"
    assert before["shares_with"] == name
    assert "balancer" not in {line["part"] for line in before["lines"]}
    assert before["monthly_usd"] < alone["monthly_usd"]

    second = into(world, qa)
    [service] = variables(world, second)["services"]
    inside = variables(world, second)["inside"]
    assert inside["vpc_id"] == "vpc-1"
    assert inside["doors"] == {service: {"port": 14100, "vpc_origin_id": "vo_0"}}
    assert variables(world, second)["doors"] == 0
    assert world.get(f"/environments/{qa.id}")["lives_with"] == name
    host = world.get(f"/environments/{world.environment.id}")
    assert host["guests"] == [f"{world.project.name} / qa"]
    # a new release keeps its door
    again = into(world, qa)
    assert variables(world, again)["inside"]["doors"] == inside["doors"]

    # the network stays while somebody lives in it
    confirm = {"confirm": "dev"}
    refused = world.post(f"/environments/{world.environment.id}/destroy", confirm, 409)
    assert "qa" in refused["error"]["message"]
    refused = world.post(f"/environments/{world.environment.id}/detach", {"name": "dev"}, 409)
    assert "qa" in refused["error"]["message"]
    world.post(f"/environments/{qa.id}/destroy", {"confirm": "qa"})
    assert world.run("destroy") == "DESTROYED"
    assert world.get(f"/environments/{world.environment.id}")["guests"] == []
    world.post(f"/environments/{world.environment.id}/destroy", confirm)
    assert world.run("destroy") == "DESTROYED"


def test_production_and_whoever_wants_to_live_alone(world: World) -> None:
    world.release()
    own = {"allowed_cidrs": ["203.0.113.7/32"], "network": "own"}
    for environment in (another(world, "alone", settings=own), another(world, "p", size="staging")):
        made = variables(world, into(world, environment))
        assert (made["inside"], made["doors"]) == (None, 0)


def test_whoever_is_there_never_moves(world: World) -> None:
    own = {"allowed_cidrs": ["203.0.113.7/32"], "network": "own"}
    old = another(world, "old", settings=own)
    into(world, old)
    world.release()  # makes a network with room
    old.settings = {**old.settings, "network": "shared"}
    world.db.commit()
    assert variables(world, into(world, old))["inside"] is None


def test_when_no_door_is_left_the_next_one_makes_a_network(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sharing, "DOORS", 1)
    world.release()
    assert variables(world, into(world, another(world, "a")))["inside"] is not None
    third = variables(world, into(world, another(world, "b")))
    assert (third["inside"], third["doors"]) == (None, 1)
    # a plan that nobody approved holds its door as well, and gives it back with the environment
    waits = another(world, "c")
    world.deploy(environment_id=str(waits.id))
    held = select(NetworkGuest.host_id).where(
        NetworkGuest.environment_id == waits.id, NetworkGuest.left_at.is_(None)
    )
    assert world.db.scalar(held) is not None
    world.run("plan")
    [plan] = world.get("/overview")["waiting"]
    world.post(f"/deployments/{plan['id']}/cancel")
    assert world.client.delete(f"/environments/{waits.id}", headers=world.h).status_code == 204
    assert world.db.scalar(held) is None


def test_a_plan_may_not_take_the_network_from_its_guests() -> None:
    plan = plan_for("0b8f7f0e-0000-4000-8000-000000000001", "private_postgres")
    assert policy.network_stays(plan, ["shop / qa"]).passed
    lost = change(plan, "aws_lb.this")
    lost["actions"] = ["delete", "create"]
    check = policy.network_stays(plan, ["shop / qa"])
    assert not check.passed
    assert "shop / qa" in check.message
