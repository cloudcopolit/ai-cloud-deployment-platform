"""Whose repositories CloudPilot opens (ADR-082). The GitHub App reads every repository on which
anybody installed it. That a person knows the name of one says nothing about their right to it."""

from __future__ import annotations

from typing import Any

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.github_app import GitHubClient, get_github_client
from app.jobs import archive
from app.main import app
from app.models import Commit, Project, Repository, User
from app.modules.repositories.hosts import client_for
from app.modules.webhooks.service import handle_push
from tests.factories import headers_for, make_project, make_team
from tests.fakes import FakeGitHub, FakeRepo

OWNER, READER, THIEF = 101, 202, 303


@pytest.fixture
def github(fake_github: FakeGitHub) -> GitHubClient:
    """With the key of the App, as in production."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    client = fake_github.client(app_id="1", app_private_key=key.decode(), token="ours")
    app.dependency_overrides[get_github_client] = lambda: client
    return client


@pytest.fixture
def secret(fake_github: FakeGitHub) -> FakeRepo:
    """Somebody's private repository, with the App on it."""
    repo = fake_github.add_repo("victim", "secret", private=True, app_installed=True)
    repo.people = {"owner": (OWNER, "admin"), "reader": (READER, "read")}
    repo.add_commit("main", "first", {"Dockerfile": "FROM scratch\n"})
    return repo


def somebody(db: Session, github_id: int, login: str | None) -> tuple[User, Project]:
    user = User(github_user_id=str(github_id), github_login=login, name=login)
    db.add(user)
    db.flush()
    project = make_project(db, make_team(db, {user: "OWNER"}))
    db.commit()
    return user, project


def connect(
    client: TestClient, who: tuple[User, Project], name: str, status: int = 201
) -> dict[str, Any]:
    user, project = who
    answer = client.post(
        f"/projects/{project.id}/repositories",
        json={"url": f"https://github.com/{name}"},
        headers=headers_for(user),
    )
    assert answer.status_code == status, answer.text
    return dict(answer.json())


@pytest.mark.parametrize(
    ("github_id", "login"),
    [
        (THIEF, "thief"),
        (THIEF, "owner"),  # the name the owner had before, with another number
        (THIEF, None),  # signed in with Google: nobody knows who that is on GitHub
    ],
)
@pytest.mark.usefixtures("github", "secret")
def test_the_name_of_a_private_repository_opens_nothing(
    client: TestClient, db_session: Session, github_id: int, login: str | None
) -> None:
    who = somebody(db_session, github_id, login)
    refused = connect(client, who, "victim/secret", 404)["error"]
    unknown = connect(client, who, "victim/nothing", 404)["error"]
    # and the answer does not say that it exists
    assert refused["message"].replace("secret", "nothing") == unknown["message"]
    assert refused["code"] == unknown["code"]
    assert db_session.scalar(select(Repository.id)) is None


def test_whoever_may_read_it_can_connect_it(
    client: TestClient, db_session: Session, github: GitHubClient, secret: FakeRepo
) -> None:
    made = connect(client, somebody(db_session, READER, "reader"), "victim/secret")
    assert (made["is_private"], made["access_mode"]) == (True, "GITHUB_APP")
    repository = db_session.scalars(select(Repository)).one()
    assert repository.proven == "READ"
    code = client_for(db_session, github, repository)
    sha = secret.commits["main"][0]["sha"]
    assert code.read_file("victim", "secret", sha, "Dockerfile", 100) == b"FROM scratch\n"
    # reading is not writing: nothing appears on their page of the repository
    shown = {"branch": "main", "environment": "dev", "production": False}
    assert code.open_deployment("victim", "secret", sha, **shown) is None  # type: ignore[arg-type]
    repository.proven = "WRITE"
    code = client_for(db_session, github, repository)
    assert code.open_deployment("victim", "secret", sha, **shown) == "1"  # type: ignore[arg-type]


def test_a_public_repository_of_somebody_else_is_read_like_by_everybody(
    client: TestClient, db_session: Session, github: GitHubClient, secret: FakeRepo
) -> None:
    secret.private = False
    thief = somebody(db_session, THIEF, "thief")
    made = connect(client, thief, "victim/secret")
    assert made["access_mode"] == "TOKEN"
    repository = db_session.scalars(select(Repository)).one()
    sha = secret.commits["main"][0]["sha"]
    code = client_for(db_session, github, repository)
    shown = {"branch": "main", "environment": "dev", "production": False}
    assert code.open_deployment("victim", "secret", sha, **shown) is None  # type: ignore[arg-type]

    # it becomes private later: what the App can still read is not theirs
    secret.private = True
    address = f"/repositories/{repository.id}/sync"
    assert client.post(address, headers=headers_for(thief[0])).status_code == 404
    push = {
        "ref": "refs/heads/main",
        "after": "ab" * 20,
        "commits": [{"id": "ab" * 20, "message": "the secret plan"}],
        "repository": {"id": secret.github_id, "private": True},
    }
    assert handle_push(db_session, push) == 0
    assert "the secret plan" not in set(db_session.scalars(select(Commit.message)))


def test_somebody_with_the_right_can_show_it_later(
    client: TestClient, db_session: Session, secret: FakeRepo, github: GitHubClient
) -> None:
    secret.private = False
    who = somebody(db_session, OWNER, "somebody-new")
    made = connect(client, who, "victim/secret")
    repository = db_session.scalars(select(Repository)).one()
    assert repository.proven != "WRITE"
    who[0].github_login = "owner"
    db_session.commit()
    secret.private = True
    synced = client.post(f"/repositories/{made['id']}/sync", headers=headers_for(who[0]))
    assert synced.status_code == 200
    assert (repository.proven, repository.is_private) == ("WRITE", True)
    # a colleague who may only read does not take that away
    secret.people["owner"] = (OWNER, "read")
    client.post(f"/repositories/{made['id']}/sync", headers=headers_for(who[0]))
    assert repository.proven == "WRITE"


def test_the_token_of_this_installation_proves_nothing(
    client: TestClient, db_session: Session, fake_github: FakeGitHub, secret: FakeRepo
) -> None:
    """GITHUB_TOKEN may be able to read private repositories of whoever made it."""
    secret.app_installed = False
    ours = fake_github.client(token="ours")
    app.dependency_overrides[get_github_client] = lambda: ours
    connect(client, somebody(db_session, OWNER, "owner"), "victim/secret", 404)


def test_no_reader_of_code_goes_around_it() -> None:
    """The client that everybody gets reads only what is public; `with_app` stands in one file."""
    from pathlib import Path

    folder = Path(archive.__file__).parents[1]
    named = {
        str(path.relative_to(folder))
        for path in folder.rglob("*.py")
        if ".with_app(" in path.read_text(encoding="utf-8")
    }
    assert named == {"modules/repositories/hosts.py"}
