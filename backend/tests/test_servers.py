"""Environments on a customer's own server, from the install command to destroying: CloudPilot's
side. The agent here is a stand-in that speaks and signs like the one in go/."""

from __future__ import annotations

import base64
import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import httpx
import pytest
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.deploy import jobs, verify
from app.deploy import runner as deploy_runner
from app.models import AuditLog, Deployment, Environment, EnvironmentVariable, Server, ServerWork
from app.modules.agent import install
from app.servers import checks, names, plan, sealing, signing
from app.servers.facts import Facts
from tests.deploy_world import World, build_world
from tests.fakes import FakeGitHub

FACTS: dict[str, Any] = {
    "hostname": "vps-1",
    "os": "ubuntu",
    "os_version": "24.04",
    "os_name": "Ubuntu 24.04.5 LTS",
    "arch": "amd64",
    "cpus": 2,
    "memory_mb": 3900,
    "disk_total_gb": 80.0,
    "disk_free_gb": 61.5,
    "docker": "",
    "compose": "",
    "listeners": [{"port": 22, "process": "sshd"}],
}


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


@dataclass
class Agent:
    client: TestClient
    identity: Ed25519PrivateKey = field(default_factory=Ed25519PrivateKey.generate)
    sealing: X25519PrivateKey = field(default_factory=X25519PrivateKey.generate)
    server_id: str = ""
    facts: dict[str, Any] = field(default_factory=lambda: dict(FACTS))

    def join(self, token: str, status: int = 200) -> dict[str, Any]:
        body = {
            "token": token,
            "public_key": b64(self.identity.public_key().public_bytes_raw()),
            "sealing_key": b64(self.sealing.public_key().public_bytes_raw()),
            "version": "0.1.0",
            "facts": self.facts,
        }
        answer = self.client.post("/agent/v1/join", json=body)
        assert answer.status_code == status, answer.text
        if status == 200:
            self.server_id = answer.json()["server_id"]
        return dict(answer.json())

    def call(
        self, method: str, path: str, body: Any = None, status: int = 200, **changed: Any
    ) -> Any:
        raw = b"" if body is None else json.dumps(body).encode()
        at = changed.get("at", str(int(time.time())))
        text = signing.request_text(method, changed.get("signed_path", path), at, raw)
        answer = self.client.request(
            method,
            path,
            content=changed.get("sent", raw),
            headers={
                "Content-Type": "application/json",
                "X-CloudPilot-Server": changed.get("server", self.server_id),
                "X-CloudPilot-Time": at,
                "X-CloudPilot-Signature": b64(self.identity.sign(text)),
            },
        )
        assert answer.status_code == status, answer.text
        return answer

    def ask(self, facts: dict[str, Any] | None = None) -> dict[str, Any]:
        body = {"version": "0.1.0"} | ({"facts": facts} if facts else {})
        return dict(self.call("POST", "/agent/v1/work", body).json())

    def order(self) -> dict[str, Any]:
        """The next order, after checking CloudPilot's signature like the real agent."""
        found = self.ask()["order"]
        assert found is not None
        public = Ed25519PublicKey.from_public_bytes(
            base64.b64decode(settings.agent_signing_public_key or "")
        )
        public.verify(base64.b64decode(found["signature"]), found["body"].encode())
        order: dict[str, Any] = json.loads(found["body"])
        assert order["server_id"] == self.server_id
        return order

    def report(self, order: dict[str, Any], *steps: dict[str, Any], status: int = 204) -> None:
        address = f"/agent/v1/work/{order['id']}/report"
        self.call("POST", address, {"steps": list(steps)}, status)

    def finish(self, order: dict[str, Any], status: int = 204, **outcome: Any) -> None:
        body = {"ok": True} | outcome
        self.call("POST", f"/agent/v1/work/{order['id']}/outcome", body, status)


@pytest.fixture(autouse=True)
def _keys(monkeypatch: pytest.MonkeyPatch) -> None:
    private, public = signing.new_keys()
    monkeypatch.setattr(settings, "agent_signing_key", private)
    monkeypatch.setattr(settings, "agent_signing_public_key", public)
    monkeypatch.setattr(settings, "api_url", "https://api.example.com")


@pytest.fixture
def world(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> World:
    return build_world(client, db_session, fake_github, monkeypatch)


def add_server(world: World, name: str = "vps") -> dict[str, Any]:
    return dict(world.post(f"/teams/{world.team.id}/servers", {"name": name}, 201))


def token_in(added: dict[str, Any]) -> str:
    return next(word for word in added["by_hand"].split() if word.startswith("cps_"))


@dataclass
class OnServer:
    world: World
    agent: Agent
    environment_id: str

    def patch(self, body: dict[str, Any], status: int = 200) -> dict[str, Any]:
        answer = self.world.client.patch(
            f"/environments/{self.environment_id}", json=body, headers=self.world.h
        )
        assert answer.status_code == status, answer.text
        return dict(answer.json())

    def planned(self, **values: Any) -> dict[str, Any]:
        created = self.world.deploy(environment_id=self.environment_id, **values)
        assert self.world.run("source") == "QUEUED"
        self.world.run("plan")
        return dict(self.world.get(f"/deployments/{created['id']}"))

    def ordered(self) -> tuple[dict[str, Any], dict[str, Any]]:
        """A deployment that is approved, signed and with the agent."""
        d = self.planned()
        assert d["status"] == "AWAITING_APPROVAL", d["policy_results"]
        self.world.approve(d["id"])
        assert self.world.run("apply") == "SERVER_QUEUED"
        return d, self.agent.order()

    def release(self) -> dict[str, Any]:
        d, order = self.ordered()
        self.agent.finish(order)
        if self.world.get(f"/deployments/{d['id']}")["status"] == "VERIFY_QUEUED":
            assert self.world.run("verify") == "SUCCESS"
        return dict(self.world.get(f"/deployments/{d['id']}"))


@pytest.fixture
def vps(world: World, client: TestClient) -> OnServer:
    agent = Agent(client)
    agent.join(token_in(add_server(world)))
    address = {"address": "8.8.4.4"}
    client.patch(f"/servers/{agent.server_id}", json=address, headers=world.h)
    body = {
        "name": "live",
        "server_id": agent.server_id,
        "settings": {"access": "public"},
    }
    made = world.post(f"/projects/{world.project.id}/environments", body, 201)
    assert (made["server_id"], made["server_port"]) == (agent.server_id, 8080)
    return OnServer(world, agent, made["id"])


def statuses(d: dict[str, Any]) -> dict[str, str]:
    return {s["step_type"]: s["status"] for s in d["steps"]}


# ───────────────────────── joining ─────────────────────────
def test_a_server_joins_once_with_the_key_of_its_command(world: World, client: TestClient) -> None:
    added = add_server(world)
    assert added["server"]["status"] == "PENDING"
    assert added["command"] == added["by_hand"]  # nothing published on this installation
    assert "https://api.example.com" in added["command"]
    agent = Agent(client)
    joined = agent.join(token_in(added))
    assert joined["signing_key"] == settings.agent_signing_public_key
    Agent(client).join(token_in(added), 404)
    Agent(client).join("cps_" + "x" * 43, 404)
    Agent(client).join("cpt_" + "x" * 43, 404)
    [shown] = world.get(f"/teams/{world.team.id}/servers")
    assert (shown["status"], shown["online"], shown["public"]) == ("ACTIVE", True, False)
    assert shown["facts"]["os_name"] == "Ubuntu 24.04.5 LTS"
    assert shown["problems"] == []
    entry = world.db.scalar(select(AuditLog).where(AuditLog.action == "SERVER_CONNECTED"))
    assert entry is not None
    assert entry.details["system"] == "Ubuntu 24.04.5 LTS"


def test_a_command_ends_and_can_be_made_again(world: World, client: TestClient) -> None:
    added = add_server(world)
    world.db.execute(update(Server).values(join_expires_at=jobs.now() - timedelta(seconds=1)))
    Agent(client).join(token_in(added), 404)
    again = world.post(f"/servers/{added['server']['id']}/install-command")
    first = Agent(client)
    first.join(token_in(again))
    # set up again: the new keys replace the old ones, which stop working
    second = Agent(client)
    second.join(token_in(world.post(f"/servers/{first.server_id}/install-command")))
    assert second.server_id == first.server_id
    second.ask()
    first.call("POST", "/agent/v1/work", {"version": "1"}, 401)


def test_every_request_is_signed_for_its_address_body_and_time(vps: OnServer) -> None:
    agent, path, body = vps.agent, "/agent/v1/work", {"version": "1"}
    agent.call("POST", path, body)
    for wrong in (
        {"signed_path": "/agent/v1/other"},
        {"sent": b'{"version": "2"}'},
        {"at": str(int(time.time()) - 600)},
        {"at": "yesterday"},
        {"server": str(uuid.uuid4())},
        {"server": "vps"},
    ):
        agent.call("POST", path, body, 401, **wrong)
    agent.identity = Ed25519PrivateKey.generate()
    agent.call("POST", path, body, 401)
    assert vps.world.client.post(path, json=body).status_code == 401


def test_removing_a_server_ends_its_access_at_once(vps: OnServer) -> None:
    world, server = vps.world, vps.agent.server_id
    d, order = vps.ordered()
    gone = world.client.delete(f"/servers/{server}", headers=world.h)
    assert gone.status_code == 204
    vps.agent.call("POST", "/agent/v1/work", {"version": "1"}, 401)
    vps.agent.finish(order, 401)
    assert world.get(f"/teams/{world.team.id}/servers") == []
    again = world.client.post(f"/servers/{server}/install-command", headers=world.h)
    assert again.status_code == 409
    # what CloudPilot cannot reach it does not claim to have cleaned
    world.db.execute(update(Deployment).values(status="TIMED_OUT"))
    world.db.commit()
    world.post(f"/environments/{vps.environment_id}/destroy", {"confirm": "live"})
    assert world.run("destroy") == "DESTROYED"
    check = world.get(f"/deployments/{d['id']}")["destroy_check"]
    assert check["clean"] is False


# ───────────────────────── a release ─────────────────────────
def test_from_a_plan_to_an_application_on_the_server(vps: OnServer) -> None:
    world, agent = vps.world, vps.agent
    d = vps.planned()
    assert (d["status"], d["server_name"], d["aws_account_id"]) == (
        "AWAITING_APPROVAL",
        "vps",
        None,
    )
    changes = {r["address"]: r["action"] for r in d["plan_summary"]["resources"]}
    assert changes["Docker Engine, from Docker's own packages"] == "create"
    assert changes["Database files"] == "create"
    assert changes["Address: port 8080"] == "create"
    assert d["cost_estimate"] is None
    assert statuses(d)["SOURCE"] == "SUCCESS"
    assert agent.ask() == {"order": None, "seconds": 3}  # something is on its way

    world.approve(d["id"])
    assert world.run("apply") == "SERVER_QUEUED"
    order = agent.order()
    assert agent.ask()["order"] is None  # given out once
    text = order["plan"]
    assert hashlib.sha256(text.encode()).hexdigest() == order["plan_hash"] == d["plan_hash"]
    wanted = json.loads(text)
    [service] = wanted["services"]
    assert service["copies"] == 1
    assert service["memory_mb"] == 512
    assert wanted["site"]["port"] == 8080
    assert wanted["database"]["image"].startswith("public.ecr.aws/docker/library/postgres:17")
    assert "@sha256:" in wanted["proxy_image"]

    source = agent.call("GET", f"/agent/v1/work/{order['id']}/source").content
    assert hashlib.sha256(source).hexdigest() == wanted["source"]["sha256"]

    agent.report(order, {"step": "APPLY", "status": "RUNNING"})
    agent.report(
        order,
        {"step": "APPLY", "status": "SUCCESS", "message": "Docker 29 installed"},
        {"step": "BUILD", "status": "SUCCESS", "log": ["#1 done", "password=hunter2secret"]},
    )
    now = world.get(f"/deployments/{d['id']}")
    assert (now["status"], statuses(now)["BUILD"]) == ("APPLYING", "SUCCESS")
    build = next(s for s in now["steps"] if s["step_type"] == "BUILD")
    assert "hunter2" not in json.dumps(build)
    things = [{"type": "container", "name": "web", "id": "c1"}]
    agent.finish(order, resources=things)
    assert world.run("verify") == "SUCCESS"
    live = world.get(f"/deployments/{d['id']}")
    assert live["url"] == "http://8.8.4.4:8080"
    assert live["outputs"]["health_url"] == "http://8.8.4.4:8080/health"
    assert [r["resource_name"] for r in live["resources"]] == ["web"]
    assert agent.ask() == {"order": None, "seconds": 20}
    agent.report(order, status=409)  # too late


def test_a_failed_release_says_what_the_server_said(vps: OnServer) -> None:
    d, order = vps.ordered()
    vps.agent.report(order, {"step": "BUILD", "status": "FAILED", "message": "npm ERR! missing"})
    vps.agent.finish(order, ok=False, code="BUILD_FAILED", message="The build of web failed.")
    failed = vps.world.get(f"/deployments/{d['id']}")
    assert (failed["status"], failed["error_code"]) == ("FAILED", "BUILD_FAILED")
    step = next(s for s in failed["steps"] if s["step_type"] == "BUILD")
    assert step["error_message"] == "npm ERR! missing"


def test_going_back_brings_the_values_of_that_release(vps: OnServer) -> None:
    world = vps.world
    variables = f"/environments/{vps.environment_id}/variables"

    def set_secret(value: str) -> None:
        body = {"set": [{"name": "API_KEY", "kind": "secret", "value": value}]}
        assert world.client.put(variables, json=body, headers=world.h).status_code == 200

    set_secret("first")
    first = vps.release()
    assert world.get(variables)["pending"] is False
    set_secret("second")
    assert world.get(variables)["pending"] is True
    vps.release()
    back = world.post(f"/environments/{vps.environment_id}/rollback", status=201)
    assert statuses(back)["SOURCE"] == "SKIPPED"
    assert statuses(back)["BUILD"] == "QUEUED"  # the server looks whether it still has it
    assert world.run("plan") == "AWAITING_APPROVAL"
    world.approve(back["id"])
    world.run("apply")
    order = vps.agent.order()
    sealed = json.loads(order["plan"])["secrets"]["API_KEY"]
    private = vps.agent.sealing.private_bytes_raw()
    opened = sealing.open_sealed(private, sealed, f"{order['seal_context']}/API_KEY")
    assert opened == "first"
    assert json.loads(order["plan"])["commit"] == first["commit_sha"]


def test_an_order_waits_an_hour_and_can_be_cancelled(vps: OnServer) -> None:
    world = vps.world
    d = vps.planned()
    world.approve(d["id"])
    world.run("apply")
    assert world.post(f"/deployments/{d['id']}/cancel")["status"] == "CANCELLED"
    assert vps.agent.ask()["order"] is None
    d = vps.planned()
    world.approve(d["id"])
    world.run("apply")
    world.db.execute(update(ServerWork).values(expires_at=jobs.now() - timedelta(seconds=1)))
    world.db.commit()
    assert vps.agent.ask()["order"] is None
    assert deploy_runner.on_server.sweep(world.db) == 1
    lost = world.get(f"/deployments/{d['id']}")
    assert (lost["status"], lost["error_code"]) == ("FAILED", "SERVER_DID_NOT_ANSWER")


def test_a_plan_that_was_changed_after_the_approval_is_not_signed(vps: OnServer) -> None:
    world = vps.world
    d = vps.planned()
    world.approve(d["id"])
    row = world.db.get_one(Deployment, uuid.UUID(d["id"]))
    changed = {**row.config["server_plan"], "proxy_image": "evil"}
    row.config = {**row.config, "server_plan": changed}
    world.db.commit()
    assert world.run("apply") == "FAILED"
    assert world.db.scalar(select(ServerWork)) is None


# ───────────────────────── destroying ─────────────────────────
def test_destroying_keeps_the_last_backup_and_says_where(vps: OnServer) -> None:
    world, agent = vps.world, vps.agent
    world.client.patch(
        f"/environments/{vps.environment_id}",
        json={"settings": {"database": {"final_snapshot": True}}},
        headers=world.h,
    )
    d = vps.release()
    address = f"/environments/{vps.environment_id}/destroy"
    world.post(address, {"confirm": "live"})
    assert world.run("destroy") == "SERVER_QUEUED"
    refused = world.client.post(f"/deployments/{d['id']}/cancel", headers=world.h)
    assert refused.status_code == 409
    order = agent.order()
    assert (order["kind"], order["final_backup"]) == ("DESTROY", True)
    assert order["app"].startswith("cp-")
    agent.report(order, {"step": "DESTROY", "status": "RUNNING"})
    assert world.get(f"/deployments/{d['id']}")["status"] == "DESTROYING"
    agent.finish(order, ok=False, code="IN_USE", message="A volume is busy.", remaining=["data"])
    stuck = world.get(f"/deployments/{d['id']}")
    assert (stuck["status"], stuck["destroy_check"]["remaining"]) == ("DESTROY_FAILED", ["data"])
    world.post(address, {"confirm": "live"})
    world.run("destroy")
    agent.finish(agent.order(), kept=["/var/backups/cloudpilot/x/final.dump"])
    done = world.get(f"/deployments/{d['id']}")
    assert (done["status"], done["destroy_check"]["clean"]) == ("DESTROYED", True)
    assert done["destroy_check"]["kept"] == ["/var/backups/cloudpilot/x/final.dump"]


# ───────────────────────── where environments live ─────────────────────────
def test_an_environment_lives_in_one_place(vps: OnServer) -> None:
    world, account = vps.world, str(vps.world.account.id)
    vps.patch({"aws_account_id": account, "server_id": vps.agent.server_id}, 400)
    other = world.post(
        f"/projects/{world.project.id}/environments",
        {"name": "second", "server_id": vps.agent.server_id},
        201,
    )
    assert other["server_port"] == 8081
    moved = vps.patch({"aws_account_id": account})
    assert (moved["server_id"], moved["server_port"]) == (None, None)
    vps.patch({"server_id": vps.agent.server_id})
    vps.patch({"server_id": str(uuid.uuid4())}, 404)
    vps.release()
    vps.patch({"aws_account_id": account}, 409)


def test_a_secret_is_sealed_and_belongs_to_one_server(vps: OnServer, client: TestClient) -> None:
    world = vps.world
    path = f"/environments/{vps.environment_id}/variables"
    body = {"set": [{"name": "API_KEY", "kind": "secret", "value": "s3cret-value"}]}
    answer = client.put(path, json=body, headers=world.h)
    assert "s3cret" not in answer.text
    row = world.db.scalar(select(EnvironmentVariable).where(EnvironmentVariable.name == "API_KEY"))
    assert row is not None
    assert row.plain_value is None
    assert row.sealed_value is not None
    assert "s3cret" not in row.sealed_value
    private = vps.agent.sealing.private_bytes_raw()
    context = f"{vps.environment_id}/API_KEY"
    assert sealing.open_sealed(private, row.sealed_value, context) == "s3cret-value"
    with pytest.raises(InvalidTag):  # another name, another environment
        sealing.open_sealed(private, row.sealed_value, f"{vps.environment_id}/OTHER")
    second = Agent(client)
    second.join(token_in(add_server(world, "other")))
    vps.patch({"server_id": second.server_id})
    blocked = vps.planned()
    assert blocked["status"] == "BLOCKED"
    rule = next(r for r in blocked["policy_results"] if r["id"] == "secrets")
    assert "cannot read API_KEY" in rule["message"]


def test_a_server_that_never_joined_or_went_silent(world: World, vps: OnServer) -> None:
    waiting = add_server(world, "later")["server"]["id"]
    made = world.post(
        f"/projects/{world.project.id}/environments",
        {"name": "early", "server_id": waiting, "settings": {"access": "public"}},
        201,
    )
    refused = world.deploy(400, environment_id=made["id"])
    assert refused["error"]["details"][0]["code"] == "SERVER_NOT_CONNECTED"
    body = {"set": [{"name": "A", "kind": "secret", "value": "x"}]}
    path = f"/environments/{made['id']}/variables"
    assert world.client.put(path, json=body, headers=world.h).status_code == 409
    world.db.execute(update(Server).values(last_seen_at=jobs.now() - timedelta(hours=1)))
    world.db.commit()
    refused = world.deploy(400, environment_id=vps.environment_id)
    assert "has not been heard of" in refused["error"]["message"]


def test_a_domain_counts_once_it_leads_to_the_server(
    vps: OnServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    world, address = vps.world, f"/environments/{vps.environment_id}/domain"
    monkeypatch.setattr(names, "addresses_of", lambda _: {"198.51.100.9"})
    added = world.post(address, {"name": "shop.example.com"}, 201)
    assert added["status"] == "PENDING_VALIDATION"
    [record] = added["records"]
    assert (record["type"], record["value"]) == ("A", "8.8.4.4")
    other = world.post(
        f"/projects/{world.project.id}/environments",
        {"name": "second", "server_id": vps.agent.server_id},
        201,
    )
    same = f"/environments/{other['id']}/domain"
    taken = world.client.post(same, json={"name": "shop.example.com"}, headers=world.h)
    assert taken.status_code == 409
    monkeypatch.setattr(names, "addresses_of", lambda _: {"8.8.4.4"})
    assert world.get(address)["status"] == "ISSUED"
    live = vps.release()
    assert live["url"] == "https://shop.example.com"
    removed = world.client.delete(address, headers=world.h)
    assert removed.status_code == 204


def test_the_estimate_counts_memory_instead_of_money(vps: OnServer) -> None:
    found = vps.world.get(f"/environments/{vps.environment_id}/estimate")
    assert (found["monthly_usd"], found["region"]) == (0, None)
    assert found["memory_mb"] == 512 + checks.DATABASE_MB


def test_one_image_of_ones_own_is_for_aws(vps: OnServer) -> None:
    image = "1.dkr.ecr.eu-west-1.amazonaws.com/mine@sha256:" + "a" * 64
    source = {"type": "image", "image_uri": image}
    refused = vps.world.deploy(400, environment_id=vps.environment_id, source=source)
    assert "On a server" in refused["error"]["message"]


# ───────────────────────── rules ─────────────────────────
def server_plan(**changed: Any) -> dict[str, Any]:
    service = {"name": "web", "memory_mb": 512, "copies": 1}
    base = {
        "services": [service],
        "database": None,
        "cache": None,
        "site": {"domain": "", "port": 8080, "routes": [{"path": "/", "service": "web"}]},
    }
    return base | changed


def verdicts(
    wanted: dict[str, Any], facts: dict[str, Any] | None = None, **around: Any
) -> dict[str, str]:
    values: dict[str, Any] = {"before": None, "others": [], "unsealed": []} | around
    found = checks.check(wanted, Facts.model_validate(FACTS | (facts or {})), **values)
    return {c.id: c.message for c in found if not c.passed}


def test_rules_for_a_server() -> None:
    assert verdicts(server_plan()) == {}
    assert "not supported" in verdicts(server_plan(), {"os": "arch", "os_name": "Arch"})["system"]
    assert verdicts(server_plan(), {"os": "rocky", "os_version": "9.5"}) == {}
    assert "at least 5 GB" in verdicts(server_plan(), {"disk_free_gb": 2.0})["disk"]
    big = server_plan(services=[{"name": "web", "memory_mb": 2048, "copies": 2}])
    assert "a larger server" in verdicts(big)["memory"]
    crowded = verdicts(server_plan(), others=[server_plan(), big])
    assert "next to 2 other environments" in crowded["memory"]
    nginx = {"listeners": [{"port": 443, "process": "nginx"}, {"port": 80, "process": ""}]}
    domain = {"domain": "a.example.com", "port": 0, "routes": [{"path": "/", "service": "web"}]}
    message = verdicts(server_plan(site=domain), nginx)["ports"]
    assert "80 by another program" in message
    assert "443 by nginx" in message
    ours = {"listeners": [{"port": 443, "process": "cloudpilot"}]}
    assert verdicts(server_plan(site=domain), ours) == {}
    assert verdicts(server_plan(site={"domain": "", "port": 0, "routes": []}), nginx) == {}
    before = server_plan(database={"engine": "mysql"})
    engine = {"before": before, "database": {"engine": "postgres"}}
    moved = verdicts(server_plan(database=engine["database"]), before=before)
    assert "does not move data" in moved["database"]


def test_changes_in_plain_words() -> None:
    full = server_plan(database={"engine": "postgres"}, cache={"image": "v"})
    found = {
        c.address: c.action for c in plan.changes(full, None, has_docker=True, has_proxy=False)
    }
    assert found["Web proxy (Caddy) for all applications"] == "create"
    assert found["Database (postgres)"] == "create"
    assert "Docker Engine, from Docker's own packages" not in found
    later = server_plan(database={"engine": "postgres", "image": "17.9"})
    found = {
        c.address: c.action for c in plan.changes(later, full, has_docker=True, has_proxy=True)
    }
    assert found == {"Database": "update", "Cache": "delete", "Container web": "update"}
    other = server_plan(services=[{"name": "api", "memory_mb": 1, "copies": 1}])
    found = {
        c.address: c.action for c in plan.changes(other, full, has_docker=True, has_proxy=True)
    }
    assert (found["Container api"], found["Container web"]) == ("create", "delete")


# ───────────────────────── addresses a customer names ─────────────────────────
def test_a_check_never_goes_into_our_own_network(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, text="ok")

    def visit(url: str) -> verify.HealthResult:
        transport = names.PublicOnly(httpx.MockTransport(answer))
        return verify.http_health(url, timeout_s=0, transport=transport)

    for inside in ("127.0.0.1", "10.0.0.7", "169.254.169.254", "::1"):
        monkeypatch.setattr(names, "addresses_of", lambda _, inside=inside: {inside, "8.8.8.8"})
        assert visit("https://shop.example.com/health").passed is False
    monkeypatch.setattr(names, "addresses_of", lambda _: set())
    assert visit("https://shop.example.com/health").passed is False
    assert seen == []
    monkeypatch.setattr(names, "addresses_of", lambda _: {"8.8.8.8"})
    assert visit("https://shop.example.com/health").passed is True
    assert seen[0].url.host == "8.8.8.8"
    assert seen[0].headers["host"] == "shop.example.com"
    assert seen[0].extensions["sni_hostname"] == "shop.example.com"
    monkeypatch.undo()
    assert names.addresses_of("127.0.0.1") == {"127.0.0.1"}
    assert names.addresses_of("no-such-name.invalid") == set()
    assert names.is_public("not an address") is False


# ───────────────────────── installing ─────────────────────────
def test_the_install_script_checks_what_it_downloads(
    world: World, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert client.get("/agent/install.sh").status_code == 503
    monkeypatch.setattr(settings, "agent_download_url", "https://dl.example.com/agent/")
    monkeypatch.setattr(settings, "agent_checksums", f"amd64:{'a' * 64},arm64:{'b' * 64}")
    script = client.get("/agent/install.sh").text
    assert "API=https://api.example.com\n" in script
    assert "a" * 64 in script
    assert "sha256sum -c" in script
    assert script.rstrip().splitlines()[-1].startswith('main "$@"')
    assert install.checksums()["arm64"] == "b" * 64
    command = add_server(world)["command"]
    assert command.startswith("curl -fsSL https://api.example.com/agent/install.sh | sudo sh -s --")


def test_without_keys_there_are_no_servers(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "agent_signing_public_key", None)
    monkeypatch.setattr(settings, "agent_signing_key", None)
    refused = world.client.post(
        f"/teams/{world.team.id}/servers", json={"name": "x"}, headers=world.h
    )
    assert refused.status_code == 503
    assert signing.can_sign() is False
    with pytest.raises(RuntimeError, match="AGENT_SIGNING_KEY"):
        signing.sign("x")


def test_ports_are_free_ones(world: World, client: TestClient) -> None:
    agent = Agent(client)
    agent.facts["listeners"] = [{"port": 8080, "process": "jenkins"}]
    agent.join(token_in(add_server(world)))
    body = {"name": "live", "server_id": agent.server_id}
    made = world.post(f"/projects/{world.project.id}/environments", body, 201)
    assert made["server_port"] == 8081
    row = world.db.get_one(Environment, uuid.UUID(made["id"]))
    assert row.server_id == uuid.UUID(agent.server_id)
