"""A run on GitHub Actions deploys without a stored key: whose signature counts, for what, and what
the key it gets can do."""

from __future__ import annotations

import time
import uuid
from datetime import timedelta
from typing import Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.integrations import ci_runs
from app.models import ApiToken, AuditLog, Delivery, Environment, Repository, TeamMember
from app.modules.delivery.progress import now
from tests.deploy_world import FakeWorkspace, World, build_world
from tests.factories import headers_for, make_user
from tests.fakes import FakeGitHub, FakeRepo
from tests.test_delivery import NEW_CODE, settle

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The keys of GitHub and GitLab, and every time somebody asked for them."""
    seen: list[str] = []
    public = jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key(), as_dict=True)

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        kid = "k1" if str(request.url).startswith(ci_runs.ISSUER) else "g1"
        named = {**public, "kid": kid, "use": "sig", "alg": "RS256"}
        return httpx.Response(200, json={"keys": [named]})

    transport = httpx.MockTransport(answer)
    fresh = {host: ci_runs.Keys(kept._url, transport) for host, kept in ci_runs.keys.items()}
    monkeypatch.setattr(ci_runs, "keys", fresh)
    return seen


@pytest.fixture
def world(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
    asked: list[str],
) -> World:
    del asked
    return build_world(client, db_session, fake_github, monkeypatch)


def remote(world: World) -> FakeRepo:
    [repo] = world.github.repos.values()
    return repo


def signed(world: World, key: Any = KEY, kid: str = "k1", **claims: Any) -> str:
    at = int(time.time())
    said = {
        "iss": "https://token.actions.githubusercontent.com",
        "aud": settings.api_url,
        "iat": at,
        "nbf": at - 5,
        "exp": at + 300,
        "repository_id": str(remote(world).github_id),
        "repository": f"acme/{remote(world).name}",
        "ref": "refs/heads/main",
        "sha": "a" * 40,
        "run_id": "77",
        "actor": "sara",
    } | claims
    said = {name: value for name, value in said.items() if value is not None}
    return jwt.encode(said, key, algorithm="RS256", headers={"kid": kid})


def trust(world: World, status: int = 201, **data: Any) -> Any:
    where = f"/environments/{world.environment.id}/pipelines"
    [repository] = world.get(where)["repositories"]
    body = {"repository_id": repository["id"], "ref": "refs/heads/main"} | data
    return world.post(where, body, status)


def sign_in(world: World, status: int = 200, token: str | None = None, **data: Any) -> Any:
    body = {"token": token or signed(world), **data}
    answer = world.client.post("/pipelines/sign-in", json=body)
    assert answer.status_code == status, answer.text
    return answer.json()


# ───────────────────────── who ─────────────────────────
def test_an_admin_trusts_a_repository_on_a_branch(world: World) -> None:
    where = f"/environments/{world.environment.id}/pipelines"
    assert "Nobody allowed" in sign_in(world, 403)["error"]["message"]
    made = trust(world)
    assert made["created_by_name"] == world.owner.name
    seen = world.get(where)
    assert (seen["trusts"], seen["api_url"]) == ([made], settings.api_url)
    assert seen["reference"].endswith("/dev")
    got = sign_in(world, environment=seen["reference"])
    assert got["environment_id"] == str(world.environment.id)
    assert sign_in(world, environment=str(world.environment.id))["token"] != got["token"]

    member = make_user(world.db, "Member")
    world.db.add(TeamMember(team_id=world.team.id, user_id=member.id, role="DEVELOPER"))
    world.db.commit()
    body = {"repository_id": str(uuid.uuid4()), "ref": "refs/heads/main"}
    refused = world.client.post(where, json=body, headers=headers_for(member))
    assert refused.status_code == 403
    world.post(where, body, 404)
    for wrong in ("main", "refs/heads/", "refs/pull/1/merge", "refs/heads/a*b", "refs/heads/a b"):
        trust(world, 422, ref=wrong)

    note = world.db.scalar(select(AuditLog).where(AuditLog.action == "PIPELINE_SIGNED_IN"))
    assert note is not None
    assert (note.details["run"], note.details["started_by"]) == ("77", "sara")


@pytest.mark.parametrize(
    ("claims", "says"),
    [
        ({"ref": "refs/heads/feature"}, "from refs/heads/feature"),
        ({"ref": "refs/pull/3/merge"}, "from refs/pull/3/merge"),
        ({"repository_id": "1"}, "Nobody allowed"),
    ],
)
def test_other_runs_get_nothing(world: World, claims: dict[str, Any], says: str) -> None:
    trust(world)
    answer = sign_in(world, 403, signed(world, **claims))
    assert says in answer["error"]["message"]


def test_tags_and_environments_on_github(world: World) -> None:
    trust(world, ref="refs/tags/v*", job_environment="production")
    sign_in(world, 403, signed(world, ref="refs/tags/v2"))
    sign_in(world, 403, signed(world, ref="refs/tags/x2", environment="production"))
    sign_in(world, 200, signed(world, ref="refs/tags/v2", environment="production"))


@pytest.mark.parametrize(
    ("more", "says"),
    [
        ({"key": OTHER}, "not a token of GitHub"),
        ({"iss": "https://token.example.com"}, "not a token of GitHub"),
        ({"aud": "https://github.com/acme"}, "made for somebody else"),
        ({"exp": 1}, "has expired"),
        ({"nbf": int(time.time()) + 900}, "not a token of GitHub"),
        ({"repository_id": None}, "not a token of GitHub"),
        ({"kid": "k9"}, "Nobody knows the key"),
    ],
)
def test_only_githubs_signature_for_this_address_counts(
    world: World, more: dict[str, Any], says: str
) -> None:
    trust(world)
    assert says in sign_in(world, 401, signed(world, **more))["error"]["message"]


def of_gitlab(world: World, **claims: Any) -> str:
    """What GitLab CI puts into the variable that a job names under id_tokens."""
    at = int(time.time())
    number = str(remote(world).github_id)
    said = {
        "iss": settings.gitlab_url,
        "aud": settings.api_url,
        "iat": at,
        "nbf": at - 5,
        "exp": at + 300,
        "project_id": number,
        "project_path": "acme/shop/backend",
        "ref": "main",
        "ref_type": "branch",
        "ref_path": "refs/heads/main",
        "sha": "a" * 40,
        "pipeline_id": "88",
        "user_login": "omar",
    } | claims
    return jwt.encode(said, KEY, algorithm="RS256", headers={"kid": "g1"})


def test_a_job_on_gitlab_is_one_of_gitlab(world: World, asked: list[str]) -> None:
    trust(world)
    # the same number at the other host is another repository
    refused = sign_in(world, 403, of_gitlab(world))["error"]["message"]
    assert "Nobody allowed acme/shop/backend" in refused
    assert asked[-1] == f"{settings.gitlab_url}/oauth/discovery/keys"

    world.db.execute(update(Repository).values(host="GITLAB"))
    world.db.commit()
    assert trust(world)["host"] == "GITLAB"
    assert sign_in(world, 200, of_gitlab(world))["token"]
    note = world.db.scalar(select(AuditLog).where(AuditLog.action == "PIPELINE_SIGNED_IN"))
    assert note is not None
    assert (note.details["run"], note.details["started_by"]) == ("88", "omar")

    request = of_gitlab(world, ref="fix", ref_path="refs/merge-requests/4/head")
    assert "from refs/merge-requests/4/head" in sign_in(world, 403, request)["error"]["message"]
    sign_in(world, 401, of_gitlab(world, project_id=None))
    sign_in(world, 401, of_gitlab(world, aud="https://somebody.example.com"))
    # GitHub's name on it does not make GitLab's key count
    sign_in(world, 401, of_gitlab(world, iss=ci_runs.ISSUER))
    sign_in(world, 401, signed(world, iss=settings.gitlab_url))
    sign_in(world, 401, of_gitlab(world, iss="https://gitlab.example.com"))


def test_an_algorithm_the_token_chooses_itself_is_refused(world: World) -> None:
    trust(world)
    body = {"iss": ci_runs.ISSUER, "aud": settings.api_url, "repository_id": "1"}
    for forged in (
        jwt.encode(body, "", algorithm="none", headers={"kid": "k1"}),
        jwt.encode(body, "public" * 8, algorithm="HS256", headers={"kid": "k1"}),
        "not.a.token.at.all.but.long.enough",
    ):
        sign_in(world, 401, forged)


def test_githubs_keys_are_kept_and_asked_for_again(
    world: World, asked: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    trust(world)
    sign_in(world)
    sign_in(world)
    github = f"{ci_runs.ISSUER}/.well-known/jwks"
    assert asked == [github]
    for _ in range(2):  # a stranger does not make us ask every time
        sign_in(world, 401, signed(world, kid="k9"))
    assert asked.count(github) == 1
    monkeypatch.setattr(ci_runs, "ASK_AGAIN_S", -1.0)
    sign_in(world, 401, signed(world, kid="k9"))
    assert asked.count(github) == 2

    def away(_: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    silent = ci_runs.Keys("https://keys.test", httpx.MockTransport(away))
    gitlab = ci_runs.keys["GITLAB"]
    monkeypatch.setattr(ci_runs, "keys", {"GITHUB": silent, "GITLAB": gitlab})
    assert "Try again" in sign_in(world, 502)["error"]["message"]
    # one host that is away does not stop the pipelines of the other
    sign_in(world, 403, of_gitlab(world))


# ───────────────────────── what the key can do ─────────────────────────
def test_the_key_is_for_one_environment_and_one_hour(world: World) -> None:
    body = {"name": "other", "aws_account_id": str(world.account.id)}
    other = world.post(f"/projects/{world.project.id}/environments", body, 201)
    trust(world)
    got = sign_in(world)
    h = {"Authorization": f"Bearer {got['token']}"}
    here = f"/environments/{world.environment.id}"
    assert world.client.get(f"{here}/variables", headers=h).status_code == 200
    assert world.client.get(f"/environments/{other['id']}", headers=h).status_code == 200
    for method, path, data in (
        ("GET", f"/environments/{other['id']}/variables", None),
        ("POST", f"/environments/{other['id']}/deliveries", {}),
        ("PATCH", here, {"protected": True}),
        ("PUT", f"{here}/variables", {"set": []}),
        ("POST", f"{here}/destroy", {"confirm": "dev"}),
        ("POST", f"{here}/pipelines", {"repository_id": other["id"], "ref": "refs/heads/x"}),
        ("GET", f"/teams/{world.team.id}/audit", None),
    ):
        refused = world.client.request(method, path, json=data, headers=h)
        assert refused.status_code == 403, (path, refused.text)
    assert world.get(f"/teams/{world.team.id}/tokens") == []

    world.db.execute(update(ApiToken).values(expires_at=now() - timedelta(seconds=1)))
    world.db.commit()
    assert world.client.get(here, headers=h).status_code == 401


def test_removing_the_trust_stops_its_keys(world: World) -> None:
    made = trust(world)
    h = {"Authorization": f"Bearer {sign_in(world)['token']}"}
    where = f"/environments/{world.environment.id}/pipelines/{made['id']}"
    assert world.client.delete(where, headers=world.h).status_code == 204
    assert world.client.get("/projects", headers=h).status_code == 401
    sign_in(world, 403)
    assert world.client.delete(where, headers=world.h).status_code == 204
    missing = f"/environments/{world.environment.id}/pipelines/{uuid.uuid4()}"
    assert world.client.delete(missing, headers=world.h).status_code == 404


def test_it_ends_with_the_person_who_allowed_it(world: World) -> None:
    trust(world)
    other = make_user(world.db, "Other")
    world.db.add(TeamMember(team_id=world.team.id, user_id=other.id, role="OWNER"))
    world.db.query(TeamMember).filter_by(user_id=world.owner.id).update({"role": "VIEWER"})
    world.db.commit()
    assert "may no longer deploy" in sign_in(world, 403)["error"]["message"]


def test_a_run_that_fits_two_environments_says_which(world: World) -> None:
    body = {"name": "other", "aws_account_id": str(world.account.id)}
    other = world.post(f"/projects/{world.project.id}/environments", body, 201)
    trust(world)
    [repository] = world.get(f"/environments/{other['id']}/pipelines")["repositories"]
    data = {"repository_id": repository["id"], "ref": "refs/heads/*"}
    world.post(f"/environments/{other['id']}/pipelines", data, 201)
    assert "several" in sign_in(world, 400)["error"]["message"]
    assert sign_in(world, environment="OTHER")["environment_id"] == other["id"]
    sign_in(world, 403, environment="nothing")


def test_only_so_many(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.pipelines import service

    monkeypatch.setattr(service, "MOST_TRUSTS", 1)
    trust(world)
    assert "remove one first" in trust(world, 400)["error"]["message"]


# ───────────────────────── what a run asks for ─────────────────────────
def test_a_run_deploys_like_a_push(world: World) -> None:
    """The rule of the environment decides about approval. Its own checks are not waited for: the
    run that asks is one of them."""
    FakeWorkspace.remembers = True
    world.release()
    remote(world).check_runs = {"deploy": ("in_progress", None)}
    world.db.execute(
        update(Environment).values(
            delivery={"approval": "new_versions", "approved_by": str(world.owner.id)}
        )
    )
    world.db.commit()
    sha = remote(world).add_commit("main", "faster", NEW_CODE)
    trust(world)
    h = {"Authorization": f"Bearer {sign_in(world)['token']}"}
    where = f"/environments/{world.environment.id}/deliveries"
    asked = world.client.post(where, json={"commit_sha": sha}, headers=h)
    assert asked.status_code in (201, 202), asked.text
    row = world.db.get_one(Delivery, uuid.UUID(asked.json()["id"]))
    assert (row.from_pipeline, row.requested_by) == (True, None)
    done = settle(world)
    assert (done["status"], done["commit_sha"]) == ("SUCCESS", sha)
