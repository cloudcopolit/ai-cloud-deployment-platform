"""Changes that make code ready for the cloud: to read, as a patch, and as a pull request."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.github_app import get_github_client
from app.main import app
from app.models import AuditLog, Repository
from tests.factories import connected_repository, headers_for, make_user, run_queued_job_inline
from tests.fakes import FakeGitHub

SERVER = "const db = connect({ host: 'db', password: 'x' })\napp.listen(3000, 'localhost')\n"
FILES = {
    "package.json": '{"name": "shop", "dependencies": {"express": "5.0.0", "pg": "8.0.0"}, '
    '"scripts": {"start": "node server.js"}}',
    "package-lock.json": '{"lockfileVersion": 3, "packages": {}}',
    "docker-compose.yml": "services:\n  db: {image: 'postgres:16'}\n",
    "server.js": SERVER,
}


@pytest.fixture
def analysis(
    client: TestClient, db_session: Session, fake_github: FakeGitHub
) -> tuple[str, dict[str, str]]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    with_a_key = fake_github.client(app_id="1", app_private_key=key.decode())
    app.dependency_overrides[get_github_client] = lambda: with_a_key
    owner = make_user(db_session, "Owner")
    _, _, repository = connected_repository(db_session, fake_github, owner, FILES)
    repository.proven = "WRITE"
    db_session.commit()
    [remote] = fake_github.repos.values()
    remote.app_installed = True
    h = headers_for(owner)
    made = client.post(f"/repositories/{repository.id}/analyses", json={}, headers=h).json()["id"]
    run_queued_job_inline(db_session, fake_github, UUID(made))
    return made, h


def proposal(client: TestClient, analysis: tuple[str, dict[str, str]]) -> dict[str, Any]:
    made: dict[str, Any] = client.get(
        f"/analyses/{analysis[0]}/proposal", headers=analysis[1]
    ).json()
    return made


def test_the_changes_are_a_patch_that_fits(
    client: TestClient, analysis: tuple[str, dict[str, str]], tmp_path: Path
) -> None:
    found = proposal(client, analysis)
    assert (found["can_open"], found["into"], found["left"]) == (True, "main", [])
    files = {file["path"]: file for file in found["files"]}
    assert files.keys() == {"server.js", "Dockerfile", "Dockerfile.dockerignore"}
    fix = files["server.js"]
    assert [(c["line"], c["reads"]) for c in fix["lines"]] == [
        (1, "DB_HOST, DB_PASSWORD"),
        (2, None),
    ]
    # git itself takes it
    (tmp_path / "server.js").write_text(SERVER)
    patch = "".join(file["patch"] for file in found["files"])
    subprocess.run(["git", "apply", "-"], cwd=tmp_path, input=patch, text=True, check=True)  # noqa: S607
    changed = (tmp_path / "server.js").read_text()
    assert "process.env.DB_HOST || 'db'" in changed
    assert "'0.0.0.0'" in changed
    assert (tmp_path / "Dockerfile").exists()


def test_a_pull_request_has_what_somebody_chose(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    analysis: tuple[str, dict[str, str]],
) -> None:
    id_, h = analysis
    design = client.post(f"/analyses/{id_}/architectures", json={}, headers=h).json()
    body = {
        "paths": ["server.js"],
        "infrastructure": {
            "architecture_id": design["architecture_id"],
            "version_number": design["version_number"],
        },
    }
    made = client.post(f"/analyses/{id_}/pull-request", json=body, headers=h)
    assert made.status_code == 201, made.text
    [remote] = fake_github.repos.values()
    paths = {file["path"] for file in remote.proposed["/git/trees"]["tree"]}
    assert "server.js" in paths
    assert "infrastructure/services.tf" in paths
    assert "Dockerfile" not in paths
    pull = remote.proposed["/pulls"]
    assert pull["base"] == "main"
    assert remote.proposed["/git/refs"]["ref"] == f"refs/heads/{pull['head']}"
    assert "`server.js`, line 1: reads `DB_HOST, DB_PASSWORD`" in pull["body"]
    entry = db_session.scalars(
        select(AuditLog).where(AuditLog.action == "PULL_REQUEST_OPENED")
    ).one()
    assert (entry.details or {})["url"] == made.json()["url"]
    crew = client.get("/overview/crew", headers=h).json()
    assert [member["done"] for member in crew if member["key"] == "REPAIR"] == [1]
    nothing: list[str] = []
    for wrong in (nothing, ["../etc/passwd"]):
        answer = client.post(f"/analyses/{id_}/pull-request", json={"paths": wrong}, headers=h)
        assert answer.status_code == 400


def test_who_may_not_write_takes_the_patch(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    analysis: tuple[str, dict[str, str]],
) -> None:
    fake_github.may_propose = False
    found = proposal(client, analysis)
    assert (found["can_open"], len(found["files"])) == (False, 3)
    assert "may only read" in found["why_not"]
    db_session.scalars(select(Repository)).one().proven = "READ"
    db_session.commit()
    assert "Nobody who may write" in proposal(client, analysis)["why_not"]
    refused = client.post(
        f"/analyses/{analysis[0]}/pull-request", json={"paths": ["server.js"]}, headers=analysis[1]
    )
    assert refused.status_code == 409
    [remote] = fake_github.repos.values()
    assert remote.proposed == {}
    stranger = headers_for(make_user(db_session))
    path = f"/analyses/{analysis[0]}/proposal"
    assert client.get(path, headers=stranger).status_code == 404
