"""A customer's server for the tests: an agent that speaks and signs like the one in go/."""

from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass, field
from typing import Any

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from fastapi.testclient import TestClient

from app.core.config import settings
from app.servers import signing
from tests.deploy_world import World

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


def check_signature(public_key: str, signature: str, about: str, text: str) -> None:
    """Like go/internal/agent/identity.go."""
    key = serialization.load_der_public_key(base64.b64decode(public_key))
    assert isinstance(key, ec.EllipticCurvePublicKey)
    said = f"cloudpilot {about} 1\n{text}".encode()
    key.verify(base64.b64decode(signature), said, ec.ECDSA(hashes.SHA384()))


@dataclass
class Agent:
    client: TestClient
    identity: Ed25519PrivateKey = field(default_factory=Ed25519PrivateKey.generate)
    sealing: X25519PrivateKey = field(default_factory=X25519PrivateKey.generate)
    server_id: str = ""
    trusts: str = ""  # the key of CloudPilot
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
            self.trusts = answer.json()["signing_key"]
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

    def ask(self, **news: Any) -> dict[str, Any]:
        """Say hello, with new facts or a new state, and hear what there is to do."""
        body = {"version": "0.1.0", "trusts": signing.name_of(self.trusts)} | news
        answer = dict(self.call("POST", "/agent/v1/work", body).json())
        if follows := answer["handover"]:
            check_signature(self.trusts, follows["signature"], "key", follows["public_key"])
            self.trusts = follows["public_key"]
        return answer

    def order(self) -> dict[str, Any]:
        """The next order, after checking CloudPilot's signature like the real agent."""
        found = self.ask()["order"]
        assert found is not None
        assert self.trusts
        check_signature(
            self.trusts, found["signatures"][signing.name_of(self.trusts)], "order", found["body"]
        )
        order: dict[str, Any] = json.loads(found["body"])
        assert order["server_id"] == self.server_id
        return order

    def report(self, order: dict[str, Any], *steps: dict[str, Any], status: int = 200) -> Any:
        address = f"/agent/v1/work/{order['id']}/report"
        return self.call("POST", address, {"steps": list(steps)}, status).json()

    def finish(self, order: dict[str, Any], status: int = 204, **outcome: Any) -> None:
        body = {"ok": True} | outcome
        self.call("POST", f"/agent/v1/work/{order['id']}/outcome", body, status)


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


def join_server(world: World, name: str = "vps") -> OnServer:
    """A server that is connected and has an environment."""
    agent = Agent(world.client)
    agent.join(token_in(add_server(world, name)))
    address = {"address": "8.8.4.4"}
    world.client.patch(f"/servers/{agent.server_id}", json=address, headers=world.h)
    body = {"name": "live", "server_id": agent.server_id, "settings": {"access": "public"}}
    made = world.post(f"/projects/{world.project.id}/environments", body, 201)
    assert (made["server_id"], made["server_port"]) == (agent.server_id, 8080)
    return OnServer(world, agent, made["id"])


def use_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    private, public = signing.new_keys()
    monkeypatch.setattr(settings, "agent_signing_key", private)
    monkeypatch.setattr(settings, "agent_signing_public_key", public)
    monkeypatch.setattr(settings, "api_url", "https://api.example.com")
