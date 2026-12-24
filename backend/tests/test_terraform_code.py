"""The infrastructure of a deployment as code to take along."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import Deployment
from tests.deploy_world import World, build_world
from tests.factories import headers_for, make_user
from tests.fakes import FakeGitHub


@pytest.fixture
def world(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> World:
    return build_world(client, db_session, fake_github, monkeypatch)


def files_of(answer: dict[str, Any]) -> dict[str, str]:
    return {file["path"]: file["content"] for file in answer["files"]}


def test_a_deployment_is_code_with_its_own_values(world: World) -> None:
    path = f"/environments/{world.environment.id}/variables"
    value = {"name": "GREETING", "kind": "plain", "value": "hello ${name}"}
    assert world.client.put(path, json={"set": [value]}, headers=world.h).status_code == 200
    created = world.deploy()
    world.run("source")
    assert world.run("plan") == "AWAITING_APPROVAL"
    code = world.get(f"/deployments/{created['id']}/code")
    assert code["name"].startswith("cp-")
    files = files_of(code)
    config = world.db.get_one(Deployment, created["id"]).config
    assert config is not None
    [image] = [s["image"] for s in config["variables"]["services"].values()]
    assert image in files["terraform.auto.tfvars"]
    assert config["variables"]["environment_id"] in files["versions.tf"]
    assert 'GREETING = "hello $${name}"' in " ".join(files["services.tf"].split())
    # "apply" starts it, because no runner of ours does
    assert "desired_count   = each.value.min_tasks" in files["modules/services/main.tf"]
    assert "Fill in first" not in files["README.md"]


def test_the_code_of_others_is_not_there(world: World, db_session: Session) -> None:
    created = world.deploy()
    theirs = headers_for(make_user(db_session))
    for path in ("code", "code.zip"):
        answer = world.client.get(f"/deployments/{created['id']}/{path}", headers=theirs)
        assert answer.status_code == 404
