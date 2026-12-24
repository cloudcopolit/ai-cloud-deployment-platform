"""What Python writes and Go reads (and the other way round) must stay the same thing. Both test
suites use go/internal/agent/testdata/wire.json; this one writes it with UPDATE_GOLDEN=1."""

from __future__ import annotations

import base64
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from app.core.config import settings
from app.modules.agent.schemas import Answer, Outcome, Question, Report, StepReport
from app.modules.observe.schemas import LogsQuestion
from app.servers import plan, sealing, signing
from app.servers.facts import Facts
from tests.server_world import check_signature

WIRE = Path(__file__).parents[2] / "go/internal/agent/testdata/wire.json"
ENVIRONMENT = "0b8f7f0e-0000-4000-8000-000000000001"
SERVER_SEED, SEALING_SEED = bytes(range(32)), bytes(range(1, 33))
IMAGE = "cloudpilot/cp-0b8f7f0e"


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


def service(name: str, tag: str, path: str | None, **more: Any) -> dict[str, Any]:
    base = {
        "image": f"{IMAGE}/{name}:{tag}",
        "port": 8080 if path else None,
        "path": path,
        "strip_path": False,
        "health_path": "/health",
        "command": None,
        "cpu": 256,
        "memory": 512,
        "min_tasks": 1,
        "max_tasks": 2,
    }
    return base | more


def full_plan(sealed: str) -> dict[str, Any]:
    recipes = [
        {
            "service": name,
            "tag": tag,
            "context": folder,
            "dockerfile": f"{folder}/Dockerfile",
            "build_args": {"VITE_API": "/api"} if name == "web" else {},
        }
        for name, tag, folder in (("web", "abc-1", "frontend"), ("api", "abc-2", "backend"))
    ]
    worker = service("api", "abc-2", None, command=["python", "worker.py"])
    return plan.build_plan(
        app="cp-0b8f7f0e",
        title="Demo Shop / live",
        release="9f86d081",
        commit="abcdef0123456789abcdef0123456789abcdef01",
        variables={
            "services": {
                "web": service("web", "abc-1", "/", health_path="/"),
                "api": service("api", "abc-2", "/api", strip_path=True, min_tasks=2),
                "jobs": worker,
            },
            "environment": {"LOG_LEVEL": "info"},
            "sealed": {"API_KEY": sealed},
            "allowed_cidrs": ["203.0.113.0/24"],
            "domain": {"name": "shop.example.com"},
            "database": {"engine": "postgres", "backup_days": 7},
            "cache": {},
            "server": {"address": "198.51.100.7", "port": 8080},
        },
        recipes=recipes,
        release_commands=[{"service": "api", "command": "python manage.py migrate"}],
        source={"sha256": "ab" * 32, "size": 1234},
    )


def written(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    private, public = signing.new_keys()
    next_private, next_public = signing.new_keys()
    monkeypatch.setattr(settings, "agent_signing_key", f"{next_private},{private}")
    recipient = X25519PrivateKey.from_private_bytes(SEALING_SEED).public_key().public_bytes_raw()
    context = sealing.context_of(ENVIRONMENT, "API_KEY")
    sealed = sealing.seal(b64(recipient), "s3cret über\nline two", context)
    text = plan.canonical(full_plan(sealed))
    body = json.dumps(
        {
            "id": "order-1",
            "server_id": "server-1",
            "kind": "DEPLOY",
            "expires_at": 4102444800,
            "plan": text,
            "plan_hash": plan.fingerprint(text),
            "seal_context": ENVIRONMENT,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    request = signing.request_text("POST", "/agent/v1/work", "1767225600", b'{"version":"1"}')
    server_key = Ed25519PrivateKey.from_private_bytes(SERVER_SEED)
    return {
        "server_seed": b64(SERVER_SEED),
        "sealing_seed": b64(SEALING_SEED),
        "signed_by": public,
        "followed_by": {
            "public_key": next_public,
            "signature": signing._signer(private).sign(signing.HANDOVER, next_public),
        },
        "secret": "s3cret über\nline two",
        "order": body,
        "order_signatures": signing.sign(body),
        "request_signature": b64(server_key.sign(request)),
        "question": Question(
            id=UUID(ENVIRONMENT),
            kind="LOGS",
            question={
                "app": "cp-0b8f7f0e",
                **LogsQuestion(
                    service="web",
                    since=datetime(2026, 1, 1, tzinfo=UTC),
                    until=datetime(2026, 1, 1, 1, tzinfo=UTC),
                    search="Error",
                ).model_dump(mode="json"),
            },
        ).model_dump(mode="json"),
    }


def test_the_examples_are_what_this_code_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    fresh = written(monkeypatch)
    if os.environ.get("UPDATE_GOLDEN"):
        WIRE.parent.mkdir(exist_ok=True)
        text = json.dumps(fresh, indent=1, ensure_ascii=False, sort_keys=True) + "\n"
        WIRE.write_text(text, encoding="utf-8")
    kept = json.loads(WIRE.read_text(encoding="utf-8"))
    assert kept["request_signature"] == fresh["request_signature"]
    assert kept["question"] == fresh["question"], "UPDATE_GOLDEN=1"

    def without_sealed(order: str) -> dict[str, Any]:
        """Sealing the same value twice gives two texts."""
        found: dict[str, Any] = json.loads(json.loads(order)["plan"])
        return found | {"secrets": None}

    assert without_sealed(kept["order"]) == without_sealed(fresh["order"]), "UPDATE_GOLDEN=1"
    sealed = json.loads(json.loads(kept["order"])["plan"])["secrets"]["API_KEY"]
    context = f"{ENVIRONMENT}/API_KEY"
    assert sealing.open_sealed(SEALING_SEED, sealed, context) == kept["secret"]
    # keys and signatures are new every time, so the kept ones are checked, not compared
    old, new = kept["signed_by"], kept["followed_by"]
    check_signature(old, new["signature"], "key", new["public_key"])
    for key in (old, new["public_key"]):
        signature = kept["order_signatures"][signing.name_of(key)]
        check_signature(key, signature, "order", kept["order"])


def test_what_the_agent_sends_is_understood() -> None:
    """Written by the Go tests (TestWhatIsSent)."""
    sent = json.loads((WIRE.parent / "sent.json").read_text(encoding="utf-8"))
    facts = Facts.model_validate(sent["facts"], strict=True)
    assert facts.used_by(5432) == "postgres"
    assert Report.model_validate(sent["report"]).steps[0] == StepReport(
        step="BUILD", status="SUCCESS", message="Built 1 of 1 images", log=["#1 DONE"]
    )
    assert Outcome.model_validate(sent["outcome"]).resources[0].name == "web"
    logs, metrics, error = (Answer.model_validate(answer) for answer in sent["answers"])
    assert logs.logs is not None
    assert logs.logs.lines[0].text == "listening"
    assert metrics.metrics is not None
    assert {(s.of, s.name) for s in metrics.metrics.series} >= {("web", "cpu"), ("site", "errors")}
    assert error.error == "this is not an application of CloudPilot"
