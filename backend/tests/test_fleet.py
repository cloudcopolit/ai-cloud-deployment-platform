"""One environment on several servers (ADR-084): who gets which order, when it is over, and what the
page says. The agents are stand-ins; the real ones do it in go/internal/agent/fleet_docker_test.go."""

from __future__ import annotations

import json
import uuid
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.deploy import jobs
from app.models import Alert, AuditLog, Environment, Server, ServerWork
from app.servers import fleet, plan
from tests.deploy_world import World, build_world
from tests.fakes import FakeGitHub
from tests.server_world import (
    FACTS,
    Agent,
    OnServer,
    add_server,
    b64,
    join_server,
    token_in,
    use_keys,
)

KNOWS = FACTS | {"can": ["fleet"]}


@pytest.fixture(autouse=True)
def _keys(monkeypatch: pytest.MonkeyPatch) -> None:
    use_keys(monkeypatch)


@pytest.fixture
def world(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> World:
    return build_world(client, db_session, fake_github, monkeypatch)


@pytest.fixture
def vps(world: World) -> OnServer:
    found = join_server(world)
    found.agent.ask(facts=KNOWS)
    return found


def another(world: World, name: str, **facts: Any) -> Agent:
    agent = Agent(world.client, facts=KNOWS | facts)
    agent.join(token_in(add_server(world, name)))
    return agent


@pytest.fixture
def second(vps: OnServer) -> Agent:
    agent = another(vps.world, "web-2")
    made = vps.patch({"other_server_ids": [agent.server_id]})
    assert (made["other_servers"], made["bridge_port"]) == (
        [{"id": agent.server_id, "name": "web-2"}],
        7443,
    )
    return agent


def step(d: dict[str, Any], name: str) -> dict[str, Any]:
    return next(s for s in d["steps"] if s["step_type"] == name)


def failed(d: dict[str, Any]) -> str:
    return " ".join(c["message"] for c in d["policy_results"] if not c["passed"])


def released(vps: OnServer, second: Agent) -> dict[str, Any]:
    d, order = vps.ordered()
    other = second.order()
    vps.agent.finish(order)
    second.finish(other)
    assert vps.world.run("verify") == "SUCCESS"
    return dict(vps.world.get(f"/deployments/{d['id']}"))


# ───────────────────────── choosing ─────────────────────────
def test_servers_are_chosen_by_who_may_change_the_environment(vps: OnServer) -> None:
    world, extra = vps.world, another(vps.world, "web-2")
    main = vps.agent.server_id
    vps.patch({"other_server_ids": [main]}, 400)
    vps.patch({"other_server_ids": [str(uuid.uuid4())]}, 404)
    too_many = [str(uuid.uuid4()) for _ in range(5)]
    assert "up to 4" in vps.patch({"other_server_ids": too_many}, 400)["error"]["message"]
    vps.patch({"other_server_ids": [extra.server_id]})
    vps.patch({"other_server_ids": [extra.server_id]})  # the same again is no change
    notes = world.db.scalars(select(AuditLog).where(AuditLog.action == "ENVIRONMENT_UPDATED"))
    assert [note.details["changed"] for note in notes] == [["other_servers"]]
    [shown] = [
        s for s in world.get(f"/teams/{world.team.id}/servers") if s["id"] == extra.server_id
    ]
    assert [(e["name"], e["main"]) for e in shown["environments"]] == [("live", False)]
    # an environment in AWS has no servers at all
    body = {"name": "cloud", "aws_account_id": str(world.account.id)}
    cloud = world.post(f"/projects/{world.project.id}/environments", body, 201)
    address = f"/environments/{cloud['id']}"
    refused = world.client.patch(
        address, json={"other_server_ids": [extra.server_id]}, headers=world.h
    )
    assert refused.status_code == 400
    # two environments of one main server use two ports
    body = {"name": "staging", "server_id": main}
    twin = world.post(f"/projects/{world.project.id}/environments", body, 201)
    twin = world.client.patch(
        f"/environments/{twin['id']}", json={"other_server_ids": [extra.server_id]}, headers=world.h
    ).json()
    assert twin["bridge_port"] == 7444


def test_what_stands_in_the_way_is_said_before_anybody_approves(
    vps: OnServer, second: Agent
) -> None:
    second.ask(facts=FACTS)
    assert "web-2: its agent is too old for this" in failed(vps.planned())
    second.ask(facts=KNOWS | {"arch": "arm64"})
    assert "web-2: it is arm64 and the images are built for amd64" in failed(vps.planned())
    second.ask(facts=KNOWS | {"memory_mb": 600})
    assert "web-2: The environment needs up to 512 MB of memory" in failed(vps.planned())
    second.ask(facts=KNOWS)
    vps.agent.ask(facts=KNOWS | {"listeners": [{"port": 7443, "process": "nginx"}]})
    assert "port 7443 by nginx" in failed(vps.planned())
    vps.agent.ask(facts=KNOWS)
    late = jobs.now() - timedelta(minutes=11)
    vps.world.db.execute(
        update(Server).where(Server.name == "web-2").values(last_seen_at=late)
    )
    vps.world.db.commit()
    assert "web-2: it has stopped calling" in failed(vps.planned())


# ───────────────────────── a release ─────────────────────────
def test_one_approval_brings_a_release_to_every_server(vps: OnServer, second: Agent) -> None:
    world = vps.world
    vps.patch({"settings": {"min_tasks": 3, "max_tasks": 9, "grows": True}})
    address = {"inner_address": "10.0.0.5"}
    world.client.patch(f"/servers/{vps.agent.server_id}", json=address, headers=world.h)
    d = vps.planned()
    assert d["status"] == "AWAITING_APPROVAL", d["policy_results"]
    changes = {r["address"]: r["action"] for r in d["plan_summary"]["resources"]}
    assert changes["Port 7443 for web-2"] == "create"
    [on_other] = [name for name in changes if name.endswith(" on web-2")]
    assert changes[on_other] == "create"
    world.approve(d["id"])
    assert world.run("apply") == "SERVER_QUEUED"

    # the main server begins
    assert second.ask()["order"] is None
    assert second.ask()["seconds"] == 3
    order = vps.agent.order()
    other = second.order()
    assert (order["plan"], order["plan_hash"]) == (other["plan"], other["plan_hash"])
    wanted = json.loads(order["plan"])
    [service] = wanted["services"]
    assert (wanted["version"], service["copies"], service["most"]) == (2, 2, 5)
    keys = [b64(a.identity.public_key().public_bytes_raw()) for a in (vps.agent, second)]
    assert wanted["fleet"] == {
        "port": 7443,
        "main": {
            "id": vps.agent.server_id,
            "name": "vps",
            "key": keys[0],
            "address": "10.0.0.5",
        },
        "others": [{"id": second.server_id, "name": "web-2", "key": keys[1]}],
    }

    # both tell how it goes, on one page
    second.report(other, {"step": "SERVERS", "status": "RUNNING", "message": "Waits for vps"})
    vps.agent.report(order, {"step": "SERVERS", "status": "RUNNING"})
    note = {"step": "SERVERS", "status": "RUNNING", "message": "Starts the release"}
    second.report(other, note | {"log": ["token=hunter2secret"]})
    vps.agent.report(order, {"step": "SERVERS", "status": "SUCCESS", "message": "Runs on 1 other"})
    shown = step(world.get(f"/deployments/{d['id']}"), "SERVERS")
    assert (shown["status"], shown["output_data"]["note"]) == ("SUCCESS", "Runs on 1 other")
    assert shown["output_data"]["servers"]["web-2"]["note"] == "Starts the release"
    assert "hunter2" not in json.dumps(shown)

    # the main one decides when it is done; the other one still tidies up
    vps.agent.finish(order)
    assert world.run("verify") == "SUCCESS"
    second.report(other, {"step": "SERVERS", "status": "SUCCESS", "message": "Has visitors"})
    second.finish(other)
    second.finish(other, 409)
    done = world.get(f"/deployments/{d['id']}")
    assert done["status"] == "SUCCESS"
    assert step(done, "SERVERS")["output_data"]["servers"]["web-2"] == {"status": "SUCCESS"}
    assert vps.patch({})["pending_settings"] == []


def test_what_fails_on_one_server_fails(vps: OnServer, second: Agent) -> None:
    world = vps.world
    d, order = vps.ordered()
    other = second.order()
    second.finish(other, ok=False, code="OTHER_SERVER_FAILED", message="it did not start")
    assert world.get(f"/deployments/{d['id']}")["status"] == "APPLYING"  # not theirs to say
    vps.agent.finish(
        order, ok=False, code="OTHER_SERVER_FAILED", message="web-2: it did not start"
    )
    done = world.get(f"/deployments/{d['id']}")
    assert (done["status"], done["error_code"]) == ("FAILED", "OTHER_SERVER_FAILED")
    assert done["error_message"] == "web-2: it did not start"

    # when the main one gave up before, the other one is not even asked
    d, order = vps.ordered()
    vps.agent.finish(order, ok=False, code="BUILD_FAILED", message="no")
    assert second.ask()["order"] is None


def test_a_server_that_is_off_is_noticed_before_anything_changes(
    vps: OnServer, second: Agent
) -> None:
    world = vps.world
    d = vps.planned()
    world.approve(d["id"])
    late = jobs.now() - timedelta(minutes=11)
    world.db.execute(update(Server).where(Server.name == "web-2").values(last_seen_at=late))
    world.db.commit()
    assert world.run("apply") == "FAILED"
    done = world.get(f"/deployments/{d['id']}")
    assert done["error_message"] == "web-2 does not call CloudPilot. Nothing was changed."
    assert world.db.scalar(select(ServerWork)) is None


def test_a_server_leaves_with_the_next_release(vps: OnServer, second: Agent) -> None:
    world = vps.world
    released(vps, second)
    assert vps.patch({"other_server_ids": []})["pending_settings"] == ["other_servers"]
    d = vps.planned()
    changes = {r["address"]: r["action"] for r in d["plan_summary"]["resources"]}
    assert (changes["Port 7443"], changes["Everything of it on web-2"]) == ("delete", "delete")
    assert [s["step_type"] for s in d["steps"]].count("SERVERS") == 0
    world.approve(d["id"])
    assert world.run("apply") == "SERVER_QUEUED"
    away = second.order()  # it need not wait for the main one
    app = plan.app_name(world.db.get_one(Environment, uuid.UUID(vps.environment_id)))
    assert (away["kind"], away["app"], away["final_backup"]) == ("DESTROY", app, False)
    order = vps.agent.order()
    assert json.loads(order["plan"])["fleet"] is None
    vps.agent.finish(order)
    assert world.run("verify") == "SUCCESS"
    second.finish(away)
    assert world.get(f"/deployments/{d['id']}")["status"] == "SUCCESS"


def test_removing_a_server_from_cloudpilot_takes_it_out(vps: OnServer, second: Agent) -> None:
    released(vps, second)
    gone = vps.world.client.delete(f"/servers/{second.server_id}", headers=vps.world.h)
    assert gone.status_code == 204
    shown = vps.patch({})
    assert (shown["other_servers"], shown["pending_settings"]) == ([], ["other_servers"])
    d, order = vps.ordered()
    assert json.loads(order["plan"])["fleet"] is None
    assert len(vps.world.db.scalars(select(ServerWork).where(ServerWork.role == "LEAVES")).all()) == 0
    assert d["status"] == "AWAITING_APPROVAL"


# ───────────────────────── taking it away ─────────────────────────
def destroying(vps: OnServer) -> None:
    vps.world.post(f"/environments/{vps.environment_id}/destroy", {"confirm": "live"})
    assert vps.world.run("destroy") == "SERVER_QUEUED"


def test_it_is_gone_when_it_is_gone_everywhere(vps: OnServer, second: Agent) -> None:
    world = vps.world
    d = released(vps, second)
    destroying(vps)
    assert second.ask()["order"] is None
    order = vps.agent.order()
    other = second.order()
    vps.agent.finish(order, kept=["/var/backups/x"])
    assert world.get(f"/deployments/{d['id']}")["status"] == "DESTROYING"
    second.finish(other)
    done = world.get(f"/deployments/{d['id']}")
    assert (done["status"], done["destroy_check"]["clean"]) == ("DESTROYED", True)
    assert done["destroy_check"]["kept"] == ["/var/backups/x"]


def test_a_silent_server_does_not_hold_up_the_end(vps: OnServer, second: Agent) -> None:
    world = vps.world
    d = released(vps, second)
    destroying(vps)
    vps.agent.finish(vps.agent.order())
    vps.agent.ask()  # it goes on calling, and the job stays alive
    assert world.get(f"/deployments/{d['id']}")["status"] == "DESTROYING"
    old = jobs.now() - timedelta(minutes=4)
    waits = ServerWork.role == "OTHER", ServerWork.status == "QUEUED"
    main = world.db.scalar(select(ServerWork).where(ServerWork.kind == "DESTROY", ServerWork.role == "MAIN"))
    assert main is not None
    world.db.execute(update(ServerWork).where(ServerWork.id == main.id).values(created_at=old))
    world.db.execute(update(ServerWork).where(*waits).values(created_at=old))
    world.db.commit()
    vps.agent.ask()
    done = world.get(f"/deployments/{d['id']}")
    assert done["status"] == "DESTROY_FAILED"
    assert done["destroy_check"]["remaining"] == [
        "web-2: It did not answer, so everything is still there."
    ]
    # trying again asks both again, and what is said now counts
    destroying(vps)
    vps.agent.finish(vps.agent.order())
    second.finish(second.order())
    assert world.get(f"/deployments/{d['id']}")["status"] == "DESTROYED"


# ───────────────────────── looking at it ─────────────────────────
def test_logs_and_numbers_come_from_every_server(vps: OnServer, second: Agent) -> None:
    world = vps.world
    released(vps, second)
    where = f"/environments/{vps.environment_id}"

    def line(at: str, text: str) -> dict[str, str]:
        return {"at": f"2026-12-23T10:00:{at}Z", "service": "web", "copy_id": "a", "text": text}

    asked = world.post(f"{where}/logs", {})
    [mine], [theirs] = vps.agent.ask()["questions"], second.ask()["questions"]
    logs = {"lines": [line("01", "one"), line("03", "three")], "more": False}
    vps.agent.call("POST", f"/agent/v1/questions/{mine['id']}/answer", {"logs": logs}, 204)
    assert world.get(f"/readings/{asked['id']}")["state"] == "WAITING"
    logs = {"lines": [line("02", "two")], "more": True}
    second.call("POST", f"/agent/v1/questions/{theirs['id']}/answer", {"logs": logs}, 204)
    found = world.get(f"/readings/{asked['id']}")
    assert [entry["text"] for entry in found["logs"]["lines"]] == ["one", "two", "three"]
    assert (found["logs"]["more"], found["message"]) == (True, None)
    gone = world.client.get(f"/readings/{asked['id']}", headers=world.h)
    assert gone.status_code == 404

    asked = world.post(f"{where}/metrics", {"hours": 1})
    [mine], [theirs] = vps.agent.ask()["questions"], second.ask()["questions"]

    def chart(of: str, name: str = "cpu") -> dict[str, Any]:
        return {"name": name, "of": of, "unit": "percent", "points": [["2026-12-23T10:00:00Z", 5]]}

    numbers = {"step_s": 60, "series": [chart("web"), chart("server"), chart("site", "errors")]}
    vps.agent.call("POST", f"/agent/v1/questions/{mine['id']}/answer", {"metrics": numbers}, 204)
    error = {"error": "the disk is full"}
    second.call("POST", f"/agent/v1/questions/{theirs['id']}/answer", error, 204)
    found = world.get(f"/readings/{asked['id']}")
    assert [s["of"] for s in found["metrics"]["series"]] == ["web", "server", "site"]
    assert found["message"] == "Without web-2: no answer from there."

    asked = world.post(f"{where}/metrics", {"hours": 1})
    [mine], [theirs] = vps.agent.ask()["questions"], second.ask()["questions"]
    for agent, question in ((vps.agent, mine), (second, theirs)):
        address = f"/agent/v1/questions/{question['id']}/answer"
        agent.call("POST", address, {"metrics": numbers}, 204)
    series = world.get(f"/readings/{asked['id']}")["metrics"]["series"]
    names = ["web", "server", "site", "web on web-2", "server on web-2"]
    assert [s["of"] for s in series] == names


def test_each_server_has_alerts_of_its_own(vps: OnServer, second: Agent) -> None:
    world = vps.world
    released(vps, second)
    vps.patch({"settings": {"alerts": {"resources": True}}})
    app = plan.app_name(world.db.get_one(Environment, uuid.UUID(vps.environment_id)))
    doing = {"cpu": 10, "memory": 10, "disk": 10, "down": 0}

    def state(cpu: float) -> dict[str, Any]:
        services = {"web": doing | {"cpu": cpu}}
        apps = {app: {"services": services, "requests": 0, "errors": 0}}
        return {"server": doing, "apps": apps}

    second.ask(state=state(99))
    vps.agent.ask(state=state(5))  # does not close what the other one said
    second.ask(state=state(99) | {"server": doing | {"disk": 95}})
    found = world.db.scalars(select(Alert).where(Alert.status == "OPEN").order_by(Alert.kind))
    assert [(a.kind, a.subject) for a in found] == [
        ("CPU_HIGH", "web on web-2"),
        ("STORAGE_LOW", "server web-2"),
    ]
    late = jobs.now() - timedelta(minutes=30)
    world.db.execute(update(Server).where(Server.name == "web-2").values(last_seen_at=late))
    world.db.commit()
    waits = world.get("/overview")["attention"]
    assert any("The server web-2 has stopped calling" in item["text"] for item in waits)


def test_copies_are_spread_and_never_fewer() -> None:
    assert [fleet.share(n, 3) for n in (1, 3, 4, 7)] == [1, 1, 2, 3]
    everything = {
        "services": [{"name": "web", "port": 80}, {"name": "jobs", "port": 0}],
        "fleet": {"others": [{"id": "b"}]},
    }
    assert [s["name"] for s in fleet.services_on(everything, "a")] == ["web", "jobs"]
    assert [s["name"] for s in fleet.services_on(everything, "b")] == ["web"]
    assert fleet.other_ids(None) == fleet.other_ids({"fleet": None}) == []
