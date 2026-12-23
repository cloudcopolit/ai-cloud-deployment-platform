"""GitLab as a host of code (ADR-083): connecting an account, what is read with it, and what
CloudPilot writes back."""

from __future__ import annotations

import base64
import contextlib
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import (
    BadRequest,
    HostRateLimited,
    HostUnauthorized,
    NotFound,
    RepositoryNotFound,
    RepositoryTooLarge,
    UpstreamError,
)
from app.integrations.gitlab import GitLabClient
from app.jobs import delivery as worker_side
from app.models import (
    AuditLog,
    Branch,
    CodeConnection,
    Commit,
    Delivery,
    Deployment,
    Repository,
    Team,
    TeamMember,
    User,
)
from app.modules.code import service as code
from app.modules.delivery import service as deliveries
from app.modules.delivery.progress import now
from app.modules.repositories.hosts import address_of, client_for
from tests.deploy_world import World, build_world
from tests.factories import headers_for, make_project, make_team, make_user
from tests.fake_gitlab import SITE, FakeGitLab, FakeProject, push_of
from tests.fakes import FakeGitHub


@pytest.fixture
def gitlab(monkeypatch: pytest.MonkeyPatch, db_session: Session) -> FakeGitLab:
    fake = FakeGitLab()
    fake.add_person("nour")
    fake.add_person("omar")
    for name, value in {
        "gitlab_url": SITE,
        "gitlab_client_id": "gitlab-app",
        "gitlab_client_secret": "gitlab-secret",
        "channel_key": base64.b64encode(b"k" * 32).decode(),
        "api_url": "https://api.example.com",
    }.items():
        monkeypatch.setattr(settings, name, value)
    monkeypatch.setattr(code, "transport", httpx.MockTransport(fake.handle))
    monkeypatch.setattr(code, "own_session", lambda: contextlib.nullcontext(db_session))
    return fake


@pytest.fixture
def shop(gitlab: FakeGitLab) -> FakeProject:
    project = gitlab.add_project("nile/backend/shop", people={"nour": "maintainer"})
    project.add_commit("main", "first", {"Dockerfile": "FROM scratch\n", "app/main.py": "x = 1\n"})
    return project


class Desk:
    """One person of one team, with a browser."""

    def __init__(self, client: TestClient, db: Session, gitlab: FakeGitLab, name: str) -> None:
        self.client, self.db, self.gitlab, self.name = client, db, gitlab, name
        self.user = make_user(db, name.title())
        self.team = make_team(db, {self.user: "OWNER"})
        self.project = make_project(db, self.team)
        db.commit()

    def ask(self, method: str, path: str, status: int = 200, body: Any = None) -> Any:
        answer = self.client.request(method, path, json=body, headers=headers_for(self.user))
        assert answer.status_code == status, answer.text
        return answer.json() if answer.content else None

    def start(self, **data: Any) -> str:
        return str(self.ask("POST", f"/teams/{self.team.id}/gitlab", body=data)["url"])

    def comes_back(self, brought: dict[str, str]) -> str:
        answer = self.client.get(
            "/gitlab/callback",
            params=brought,
            headers=headers_for(self.user),
            follow_redirects=False,
        )
        assert answer.status_code == 303
        return str(answer.headers["location"]).removeprefix(settings.frontend_url)

    def connect_account(self, person: str | None = None, **data: Any) -> CodeConnection:
        page = self.comes_back(self.gitlab.allow(self.start(**data), person or self.name))
        assert page == f"/team/{self.team.id}?tab=members"
        row = code.mine(self.db, self.team.id, self.user)
        assert row is not None
        return row

    def connect(self, path: str, status: int = 201) -> dict[str, Any]:
        where = f"/projects/{self.project.id}/repositories"
        return dict(self.ask("POST", where, status, {"url": f"{SITE}/{path}"}))

    def repository(self) -> Repository:
        return self.db.scalars(
            select(Repository).where(Repository.project_id == self.project.id)
        ).one()


@pytest.fixture
def nour(client: TestClient, db_session: Session, gitlab: FakeGitLab) -> Desk:
    return Desk(client, db_session, gitlab, "nour")


# ───────────────────────── an account ─────────────────────────
def test_an_account_is_connected_without_pasting_anything(nour: Desk) -> None:
    address = nour.start(project_id=str(nour.project.id))
    asked = {k: v[0] for k, v in parse_qs(urlsplit(address).query).items()}
    assert asked["scope"] == "read_api"  # no more than reading, until they want it
    assert asked["redirect_uri"] == "https://api.example.com/gitlab/callback"
    assert "nour" not in address
    assert nour.comes_back(nour.gitlab.allow(address, "nour")) == f"/projects/{nour.project.id}"
    seen = nour.ask("GET", f"/teams/{nour.team.id}/gitlab")
    assert (seen["available"], seen["mine"]["account_name"], seen["others"]) == (True, "nour", [])
    # nothing in the database opens anything by itself
    row = code.mine(nour.db, nour.team.id, nour.user)
    assert row is not None
    assert row.box is not None
    assert not any(key in row.box for key in (*nour.gitlab.access, *nour.gitlab.refresh))
    assert nour.db.scalar(
        select(AuditLog.action).order_by(AuditLog.created_at.desc()).limit(1)
    ) == ("CODE_CONNECTED")


def test_what_comes_back_has_to_be_what_was_asked_for(
    client: TestClient,
    db_session: Session,
    gitlab: FakeGitLab,
    nour: Desk,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    failed = "/dashboard?gitlab=failed"
    good = gitlab.allow(nour.start(), "nour")
    assert nour.comes_back({"code": "", "state": good["state"]}) == failed
    assert nour.comes_back({"code": good["code"], "state": "made-up"}) == failed
    assert nour.comes_back({"code": "made-up", "state": good["state"]}) == failed
    # a link that somebody else started would put their account into this team
    omar = Desk(client, db_session, gitlab, "omar")
    assert omar.comes_back(good) == failed
    late = code._now() + timedelta(minutes=11)
    with monkeypatch.context() as patched:
        patched.setattr(code, "_now", lambda: late)
        assert nour.comes_back(good) == failed
    assert db_session.scalar(select(CodeConnection.id)) is None
    # and who may not connect things in this team cannot start
    reader = make_user(db_session, "Reader")
    db_session.add(TeamMember(team_id=nour.team.id, user_id=reader.id, role="DEVELOPER"))
    db_session.commit()
    path = f"/teams/{nour.team.id}/gitlab"
    assert client.post(path, json={}, headers=headers_for(reader)).status_code == 403


def test_where_gitlab_is_not_set_up(nour: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "gitlab_client_secret", None)
    assert nour.ask("GET", f"/teams/{nour.team.id}/gitlab")["available"] is False
    nour.ask("POST", f"/teams/{nour.team.id}/gitlab", 503, {})
    nour.ask("GET", f"/teams/{nour.team.id}/gitlab/projects", 404)


def test_only_ones_own_projects_are_offered(
    client: TestClient, db_session: Session, gitlab: FakeGitLab, nour: Desk, shop: FakeProject
) -> None:
    gitlab.add_project("omar/diary", people={"omar": "maintainer"})
    gitlab.add_project("nile/guests", people={"nour": "guest"})
    nour.connect_account()
    path = f"/teams/{nour.team.id}/gitlab/projects"
    offered = nour.ask("GET", path)
    assert offered == [{"path": shop.path, "url": f"{SITE}/{shop.path}", "private": True}]
    assert nour.ask("GET", f"{path}?search=nothing") == []
    # a colleague who manages the team sees that it is connected, and not what is in it
    admin = make_user(db_session, "Admin")
    db_session.add(TeamMember(team_id=nour.team.id, user_id=admin.id, role="ADMIN"))
    db_session.commit()
    seen = client.get(f"/teams/{nour.team.id}/gitlab", headers=headers_for(admin)).json()
    assert (seen["mine"], [one["account_name"] for one in seen["others"]]) == (None, ["nour"])
    assert client.get(path, headers=headers_for(admin)).status_code == 404


# ───────────────────────── a repository ─────────────────────────
def test_a_private_project_is_connected_by_its_address(
    nour: Desk, shop: FakeProject, tmp_path: Path
) -> None:
    assert nour.connect(shop.path, 404)["error"]["code"] == "REPOSITORY_NOT_FOUND"
    nour.connect_account()
    made = nour.connect(f"{shop.path}/-/tree/main/app")
    assert (made["host"], made["owner"], made["name"]) == ("GITLAB", "nile/backend", "shop")
    assert (made["access_mode"], made["is_private"], made["branch_count"]) == (
        "CONNECTION",
        True,
        1,
    )
    nour.connect(shop.path, 409)
    repository = nour.repository()
    assert (repository.proven, repository.hook_id) == ("READ", None)
    client = client_for(nour.db, FakeGitHub().client(), repository)
    sha = shop.commits["main"][0]["id"]
    tree = client.get_tree("nile/backend", "shop", sha)
    assert {(e.path, e.size) for e in tree.entries} == {("Dockerfile", 13), ("app/main.py", 6)}
    assert client.read_file("nile/backend", "shop", sha, "app/main.py", 100) == b"x = 1\n"
    assert client.download_archive("nile/backend", "shop", sha, tmp_path / "a.tar.gz", 10**6) > 0
    synced = nour.ask("POST", f"/repositories/{made['id']}/sync")
    assert synced["last_synced_at"] >= made["last_synced_at"]


def test_somebody_elses_project_stays_unknown(
    client: TestClient, db_session: Session, gitlab: FakeGitLab, shop: FakeProject
) -> None:
    omar = Desk(client, db_session, gitlab, "omar")
    omar.connect_account()
    hidden, nothing = omar.connect(shop.path, 404), omar.connect("nile/backend/none", 404)
    assert hidden["error"]["message"].replace("shop", "none") == nothing["error"]["message"]
    # a guest may see that it exists, and not its code
    shop.people["omar"] = "guest"
    omar.connect(shop.path, 404)


def test_a_public_project_needs_no_account(nour: Desk, shop: FakeProject) -> None:
    shop.visibility, shop.people = "public", {}
    made = nour.connect(shop.path)
    assert (made["access_mode"], made["is_private"]) == ("ANONYMOUS", False)
    assert nour.repository().connection_id is None
    assert not any("authorization" in r.headers for r in nour.gitlab.requests)


def test_an_account_ends_and_a_colleague_takes_over(
    client: TestClient, db_session: Session, gitlab: FakeGitLab, nour: Desk, shop: FakeProject
) -> None:
    row = nour.connect_account()
    made = nour.connect(shop.path)
    token = next(iter(gitlab.refresh))
    nour.ask("DELETE", f"/teams/{nour.team.id}/gitlab/{row.id}", 204)
    assert (row.box, row.ended_reason) == (None, "Disconnected")
    assert token not in gitlab.refresh  # GitLab forgot it as well
    nour.ask("DELETE", f"/teams/{nour.team.id}/gitlab/{row.id}", 404)
    refused = nour.ask("POST", f"/repositories/{made['id']}/sync", 409)
    assert "Connect GitLab again" in refused["error"]["message"]

    # a colleague with an account of their own that can read it
    omar = make_user(db_session, "Omar")
    db_session.add(TeamMember(team_id=nour.team.id, user_id=omar.id, role="ADMIN"))
    db_session.commit()
    desk = Desk.__new__(Desk)
    desk.client, desk.db, desk.gitlab, desk.name = client, db_session, gitlab, "omar"
    desk.user, desk.team, desk.project = omar, nour.team, nour.project
    desk.connect_account()
    desk.ask("POST", f"/repositories/{made['id']}/sync", 404)  # not with one that cannot
    shop.people["omar"] = "reporter"
    desk.ask("POST", f"/repositories/{made['id']}/sync")
    taken = code.mine(db_session, nour.team.id, omar)
    assert taken is not None
    assert nour.repository().connection_id == taken.id

    # leaving the team ends it, too
    client.delete(f"/teams/{nour.team.id}/members/{omar.id}", headers=headers_for(nour.user))
    assert taken.ended_reason == "The person or the team left"


def test_another_account_does_not_slip_into_the_place_of_the_first(
    nour: Desk, shop: FakeProject
) -> None:
    nour.connect_account()
    page = nour.comes_back(nour.gitlab.allow(nour.start(), "omar"))
    assert page == "/dashboard?gitlab=failed"
    row = code.mine(nour.db, nour.team.id, nour.user)
    assert row is not None
    assert row.account_name == "nour"


# ───────────────────────── keys that live for two hours ─────────────────────────
def test_a_key_is_renewed_in_time_and_once(nour: Desk, shop: FakeProject) -> None:
    row = nour.connect_account()
    nour.connect(shop.path)
    nour.db.execute(update(CodeConnection).values(expires_at=now() + timedelta(minutes=1)))
    nour.db.commit()
    nour.db.refresh(row)
    one, other = code.client_of(row), code.client_of(row)
    assert one.get_repository("nile/backend", "shop").private
    assert other.get_repository("nile/backend", "shop").private
    assert nour.gitlab.renewed == 1  # the second one found what the first had got
    assert row.expires_at > now() + timedelta(hours=1)


def test_a_key_that_gitlab_took_back_ends_the_connection(nour: Desk, shop: FakeProject) -> None:
    row = nour.connect_account()
    made = nour.connect(shop.path)
    nour.gitlab.refresh.clear()
    nour.db.execute(update(CodeConnection).values(expires_at=now()))
    nour.db.commit()
    nour.db.refresh(row)
    refused = nour.ask("POST", f"/repositories/{made['id']}/sync", 409)
    assert "Connect GitLab again" in refused["error"]["message"]
    assert row.ended_reason == "GitLab no longer accepts it"
    with pytest.raises(HostUnauthorized):
        code._renew(row.id)


# ───────────────────────── writing back ─────────────────────────
def test_gitlab_tells_about_pushes_where_the_person_wants_it(
    client: TestClient, nour: Desk, shop: FakeProject
) -> None:
    nour.connect_account()
    nour.connect(shop.path)
    assert shop.hooks == {}
    row = nour.connect_account(writes=True)  # the same account, asked for more
    [hook] = shop.hooks.values()
    assert hook["url"] == "https://api.example.com/webhooks/gitlab"
    assert (hook["push_events"], hook["enable_ssl_verification"]) == (True, True)
    repository = nour.repository()
    assert hook["token"] != repository.hook_secret_hash

    def tell(payload: Any, secret: str | None, status: int) -> None:
        headers = {"X-Gitlab-Token": secret} if secret else {}
        answer = client.post("/webhooks/gitlab", json=payload, headers=headers)
        assert answer.status_code == status, answer.text

    sha = shop.add_commit("main", "second")
    push = push_of(shop, "main", [sha])
    tell(push, None, 401)
    tell(push, "guessed", 401)
    tell(push | {"project": {"id": 1}}, hook["token"], 401)  # the secret of another project
    tell([1], hook["token"], 400)
    known = select(Commit.sha).where(Commit.repository_id == repository.id)
    assert sha not in nour.db.scalars(known).all()
    tell(push, hook["token"], 202)
    assert sha in nour.db.scalars(known).all()
    tell({"object_kind": "note", "project": {"id": shop.number}}, hook["token"], 202)

    # less again: GitLab stops, while CloudPilot can still ask it to
    nour.connect_account()
    assert (shop.hooks, repository.hook_id, row.writes) == ({}, None, False)
    nour.connect_account(writes=True)
    assert len(shop.hooks) == 1
    nour.ask("DELETE", f"/teams/{nour.team.id}/gitlab/{row.id}", 204)
    assert shop.hooks == {}


def test_who_is_no_maintainer_gets_no_webhook(nour: Desk, shop: FakeProject) -> None:
    shop.people["nour"] = "developer"
    nour.connect_account(writes=True)
    nour.connect(shop.path)
    assert (nour.repository().proven, nour.repository().hook_id) == ("WRITE", None)


@pytest.fixture
def live(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    gitlab: FakeGitLab,
    shop: FakeProject,
    monkeypatch: pytest.MonkeyPatch,
) -> World:
    """A world whose repository is at GitLab from now on."""
    world = build_world(client, db_session, fake_github, monkeypatch)
    gitlab.people["nour"]["id"] = 700
    path = f"/teams/{world.team.id}/gitlab"
    url = world.post(path, {"writes": True})["url"]
    client.get(
        "/gitlab/callback",
        params=gitlab.allow(url, "nour"),
        headers=world.h,
        follow_redirects=False,
    )
    row = code.mine(db_session, world.team.id, world.owner)
    assert row is not None
    db_session.execute(
        update(Repository).values(
            host="GITLAB",
            host_repository_id=str(shop.number),
            owner="nile/backend",
            name="shop",
            url=f"{SITE}/{shop.path}",
            connection_id=row.id,
            proven="WRITE",
            access_mode="CONNECTION",
        )
    )
    db_session.commit()
    db_session.expire_all()
    return world


def test_a_deployment_is_shown_on_the_merge_request(live: World, shop: FakeProject) -> None:
    db = live.db
    created = live.deploy()
    live.run("source")
    repository = db.scalars(select(Repository)).one()
    branch = db.scalars(select(Branch).where(Branch.repository_id == repository.id)).first()
    commit = db.scalars(select(Commit).where(Commit.repository_id == repository.id)).first()
    assert branch is not None
    assert commit is not None
    deployment = db.get_one(Deployment, uuid.UUID(created["id"]))
    delivery = Delivery(
        environment_id=live.environment.id,
        repository_id=repository.id,
        commit_id=commit.id,
        branch_name="feature/pay",
        status="DEPLOYING",
        deployment_id=deployment.id,
        next_at=now(),
    )
    db.add(delivery)
    db.commit()
    github = live.github.client()

    def show(status: str, **outputs: Any) -> None:
        deployment.status, deployment.outputs = status, outputs
        worker_side._show(db, delivery, live.environment, deployment, github)

    show("APPLYING")
    [shown] = shop.deployments
    assert (shown["environment"], shown["sha"], shown["ref"]) == ("dev", commit.sha, "feature/pay")
    assert (shown["status"], delivery.host_deployment_id) == ("running", "1/30")
    show("SUCCESS", url="https://d111.cloudfront.net")
    assert shown["status"] == "success"
    assert shop.environments[0]["external_url"] == "https://d111.cloudfront.net"
    client = client_for(db, github, repository)
    told = {"state": "inactive", "description": "", "log_url": "", "url": None}
    assert client.set_deployment_state("nile/backend", "shop", "1/30", **told)  # type: ignore[arg-type]
    assert shop.environments[0]["state"] == "stopped"


def test_branches_are_looked_at_even_when_gitlab_tells(live: World) -> None:
    """GitLab stops telling us after some failures, and says nothing about that."""
    repository = live.db.scalars(select(Repository)).one()
    repository.hook_id = "70"
    assert deliveries.has_webhook(repository)
    assert not deliveries.hears_every_push(repository)


# ───────────────────────── the client ─────────────────────────
def plain(gitlab: FakeGitLab, token: str | None = None, **more: Any) -> GitLabClient:
    return GitLabClient(
        url=SITE,
        token=(lambda: token) if token else None,
        transport=httpx.MockTransport(gitlab.handle),
        sleep=lambda _: None,
        **more,
    )


def test_jobs_of_a_pipeline_as_checks(gitlab: FakeGitLab, shop: FakeProject) -> None:
    shop.visibility = "public"
    shop.statuses = [
        {"name": "test", "status": "success", "allow_failure": False},
        {"name": "lint", "status": "failed", "allow_failure": True},
        {"name": "deploy by hand", "status": "manual", "allow_failure": False},
        {"name": "build", "status": "running", "allow_failure": False},
        {"name": "scan", "status": "canceled", "allow_failure": False},
        {"name": "docs", "status": "skipped", "allow_failure": False},
    ]
    found = plain(gitlab).checks("nile/backend", "shop", shop.commits["main"][0]["id"])
    assert {check.name: check.state for check in found} == {
        "test": "passed",
        "build": "pending",
        "scan": "failed",
        "docs": "passed",
    }


def test_merge_requests_and_those_of_forks(gitlab: FakeGitLab, shop: FakeProject) -> None:
    shop.visibility = "public"
    shop.add_commit("feature", "pay")
    shop.open_request(7, "feature", labels=["preview"])
    shop.open_request(8, "feature", source_project_id=1)
    shop.open_request(9, "feature", sha=None)
    found = plain(gitlab).open_pull_requests("nile/backend", "shop")
    assert [(p.number, p.same_repository, p.labels) for p in found] == [
        (8, False, ()),
        (7, True, ("preview",)),
    ]


def test_a_commit_counts_only_on_the_branch_it_is_on(gitlab: FakeGitLab, shop: FakeProject) -> None:
    shop.visibility = "public"
    client, where = plain(gitlab), ("nile/backend", "shop")
    on_main, on_other = shop.commits["main"][0]["id"], shop.add_commit("other", "x")
    assert client.on_branch(*where, "main", on_main)
    assert not client.on_branch(*where, "main", on_other)
    assert not client.on_branch(*where, "main", "0" * 40)
    assert client.get_commit(*where, on_other).message == "x"
    with pytest.raises(NotFound):
        client.get_commit(*where, "0" * 40)


def test_submodules_and_limits(gitlab: FakeGitLab, shop: FakeProject, tmp_path: Path) -> None:
    shop.visibility = "public"
    sha = shop.add_commit("main", "more", {".gitmodules": "[submodule]", "big.txt": "x" * 5000})
    shop.submodules = {"vendor/ui": "ab" * 20}
    client, where = plain(gitlab, max_archive=10**6), ("nile/backend", "shop")
    assert client.get_tree(*where, sha).submodules == {"vendor/ui": "ab" * 20}
    with pytest.raises(RepositoryTooLarge):
        client.read_file(*where, sha, "big.txt", 1000)
    with pytest.raises(RepositoryTooLarge):
        plain(gitlab, max_archive=10).get_tree(*where, sha)
    for bad in ("../x", "/x", "a/../b"):
        with pytest.raises(BadRequest):
            client.read_file(*where, sha, bad, 10)
    with pytest.raises(BadRequest):
        client.get_tree(*where, "main")  # never something that moves
    with pytest.raises(RepositoryNotFound):
        client.read_file(*where, sha, "missing.txt", 10)


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (429, HostRateLimited),
        (401, HostUnauthorized),
        (301, RepositoryNotFound),
        (403, RepositoryNotFound),
        (418, UpstreamError),
        (502, UpstreamError),
    ],
)
def test_what_gitlab_refuses(gitlab: FakeGitLab, status: int, error: type[Exception]) -> None:
    gitlab.answer_with = status
    with pytest.raises(error):
        plain(gitlab).get_repository("a", "b")


def test_gitlab_is_away(monkeypatch: pytest.MonkeyPatch) -> None:
    def away(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    silent = httpx.MockTransport(away)
    client = GitLabClient(url=SITE, transport=silent, sleep=lambda _: None)
    with pytest.raises(UpstreamError):
        client.get_repository("a", "b")
    monkeypatch.setattr(code, "transport", silent)
    with pytest.raises(UpstreamError):
        code.exchange(grant_type="refresh_token", refresh_token="x")


@pytest.mark.parametrize(
    ("url", "found"),
    [
        (f"{SITE}/a/b", ("GITLAB", "a", "b")),
        (f"{SITE}/a/b/c/d.git", ("GITLAB", "a/b/c", "d")),
        (f"{SITE}/a/b/-/merge_requests/7", ("GITLAB", "a", "b")),
        ("git@gitlab.test:a/b/c.git", ("GITLAB", "a/b", "c")),
        ("https://github.com/a/b", ("GITHUB", "a", "b")),
        ("a/b", ("GITHUB", "a", "b")),
    ],
)
def test_addresses(gitlab: FakeGitLab, url: str, found: tuple[str, str, str]) -> None:
    del gitlab
    assert address_of(url) == found


@pytest.mark.parametrize("path", ["alone", "a/../b", "a//b", "a/b?x=1", "-a/b", ""])
def test_what_is_no_address(gitlab: FakeGitLab, path: str) -> None:
    del gitlab
    with pytest.raises(BadRequest):
        address_of(f"{SITE}/{path}")


# ───────────────────────── signing in ─────────────────────────
def test_somebody_signs_in_with_gitlab(
    client: TestClient, db_session: Session, gitlab: FakeGitLab
) -> None:
    gitlab.people["nour"]["two_factor_enabled"] = True
    start = client.get("/auth/gitlab/login?next=/servers", follow_redirects=False)
    address = start.headers["location"]
    asked = {k: v[0] for k, v in parse_qs(urlsplit(address).query).items()}
    assert asked["scope"] == "read_user"
    verifier = client.cookies["oauth_state"].strip('"').partition("|")[0]
    assert verifier not in address  # what proves that it is this browser stays in it
    brought = gitlab.allow(address, "nour")
    wrong = client.get(
        "/auth/gitlab/callback", params=brought | {"state": "x"}, follow_redirects=False
    )
    assert wrong.headers["location"].endswith("/login?error=gitlab_failed")
    back = client.get("/auth/gitlab/callback", params=brought, follow_redirects=False)
    assert back.headers["location"] == f"{settings.frontend_url}/servers"
    user = db_session.scalars(select(User).where(User.github_user_id == "gitlab:500")).one()
    assert (user.name, user.email, user.second_factor) == ("Nour", "nour@example.com", True)
    assert db_session.scalar(
        select(Team.id)
        .join(TeamMember, TeamMember.team_id == Team.id)
        .where(TeamMember.user_id == user.id)
    )


def test_an_address_nobody_confirmed_is_not_taken(
    client: TestClient, db_session: Session, gitlab: FakeGitLab
) -> None:
    gitlab.add_person("faker", email="owner@example.com", confirmed_at=None)
    address = client.get("/auth/gitlab/login", follow_redirects=False).headers["location"]
    client.get(
        "/auth/gitlab/callback", params=gitlab.allow(address, "faker"), follow_redirects=False
    )
    user = db_session.scalars(select(User).where(User.github_user_id.like("gitlab:%"))).one()
    assert user.email is None


def test_signing_in_where_it_is_not_set_up(
    client: TestClient, gitlab: FakeGitLab, monkeypatch: pytest.MonkeyPatch
) -> None:
    gitlab.answer_with = 500
    address = client.get("/auth/gitlab/login", follow_redirects=False).headers["location"]
    failed = client.get(
        "/auth/gitlab/callback", params=gitlab.allow(address, "nour"), follow_redirects=False
    )
    assert failed.headers["location"].endswith("gitlab_failed")
    monkeypatch.setattr(settings, "gitlab_client_id", None)
    refused = client.get("/auth/gitlab/login", follow_redirects=False)
    assert refused.headers["location"].endswith("gitlab_not_configured")
