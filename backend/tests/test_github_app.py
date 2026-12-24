"""GitHubClient unit tests against httpx.MockTransport (no network)."""

import hashlib
import hmac
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.config import settings
from app.core.errors import (
    BadRequest,
    HostRateLimited,
    HostUnauthorized,
    RepositoryNotFound,
    RepositoryTooLarge,
    UpstreamError,
)
from app.integrations.github_app import (
    GitHubClient,
    parse_repository_url,
    verify_webhook_signature,
)
from app.modules.webhooks import connect
from tests.fakes import API, RAW, FakeGitHub

SHA = "a" * 40


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://github.com/Delivery-Plus0/delivery-plus", ("Delivery-Plus0", "delivery-plus")),
        ("https://github.com/o/r.git", ("o", "r")),
        ("https://www.github.com/o/r/", ("o", "r")),
        ("git@github.com:o/my.repo.git", ("o", "my.repo")),
        ("  o/r  ", ("o", "r")),
    ],
)
def test_parse_repository_url_accepts_common_forms(url: str, expected: tuple[str, str]) -> None:
    assert parse_repository_url(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "https://gitlab.com/o/r",
        "https://github.com/o",
        "https://github.com/o/r/tree/main",
        "https://github.com/-bad/r",
        "o/..",
        "file:///etc/passwd",
        "",
    ],
)
def test_parse_repository_url_rejects_everything_else(url: str) -> None:
    with pytest.raises(BadRequest):
        parse_repository_url(url)


def test_webhook_signature_is_constant_time_hmac_sha256() -> None:
    body = b'{"zen":"x"}'
    good = "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()
    assert verify_webhook_signature("s3cret", body, good)
    assert not verify_webhook_signature("s3cret", body + b" ", good)
    assert not verify_webhook_signature("other", body, good)
    assert not verify_webhook_signature("s3cret", body, None)
    assert not verify_webhook_signature("s3cret", body, good.replace("sha256=", "sha1="))
    assert not verify_webhook_signature("", body, good)


def _private_key_pem() -> tuple[str, rsa.RSAPublicKey]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    return pem, key.public_key()


def test_app_installation_token_is_minted_cached_and_used() -> None:
    pem, public_key = _private_key_pem()
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path
        if path == "/repos/acme/private-app/installation":
            app_jwt = request.headers["authorization"].removeprefix("Bearer ")
            claims = jwt.decode(app_jwt, public_key, algorithms=["RS256"])
            assert claims["iss"] == "42"
            assert claims["exp"] - claims["iat"] <= 600  # GitHub's maximum
            return httpx.Response(200, json={"id": 7})
        if path == "/app/installations/7/access_tokens":
            return httpx.Response(
                201, json={"token": "ghs_x", "expires_at": "2099-01-01T00:00:00Z"}
            )
        if path == "/repos/acme/private-app":
            assert request.headers["authorization"] == "Bearer ghs_x"
            return httpx.Response(
                200,
                json={
                    "id": 9,
                    "name": "private-app",
                    "owner": {"login": "acme"},
                    "html_url": "https://github.com/acme/private-app",
                    "default_branch": "main",
                    "private": True,
                    "size": 1,
                },
            )
        return httpx.Response(404)

    client = GitHubClient(
        api_url=API,
        raw_url=RAW,
        app_id="42",
        app_private_key=pem,
        transport=httpx.MockTransport(handler),
    )
    client = client.with_app("READ")
    first = client.get_repository("acme", "private-app")
    second = client.get_repository("acme", "private-app")

    assert first.access_mode == "GITHUB_APP"
    assert first.private
    assert second == first
    minted = [r for r in seen if r.url.path.endswith("/access_tokens")]
    assert len(minted) == 1  # cached until shortly before expiry


def test_falls_back_to_token_then_anonymous_when_app_not_installed() -> None:
    fake = FakeGitHub()
    fake.add_repo("o", "r").add_commit("main", "x")
    with_token = fake.client(token="ghp_example")
    assert with_token.get_repository("o", "r").access_mode == "TOKEN"
    assert fake.requests[-1].headers["authorization"] == "Bearer ghp_example"
    anonymous = fake.client()
    assert anonymous.get_repository("o", "r").access_mode == "ANONYMOUS"
    assert "authorization" not in fake.requests[-1].headers


def test_tree_skips_symlinks_and_submodules() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "truncated": True,
                "tree": [
                    {"path": "a.py", "mode": "100644", "type": "blob", "sha": "1", "size": 3},
                    {"path": "run.sh", "mode": "100755", "type": "blob", "sha": "2", "size": 3},
                    {"path": "link", "mode": "120000", "type": "blob", "sha": "3", "size": 9},
                    {"path": "vendor", "mode": "160000", "type": "commit", "sha": "4"},
                    {"path": "src", "mode": "040000", "type": "tree", "sha": "5"},
                ],
            },
        )

    client = GitHubClient(api_url=API, raw_url=RAW, transport=httpx.MockTransport(handler))
    tree = client.get_tree("o", "r", SHA)
    assert [e.path for e in tree.entries] == ["a.py", "run.sh"]
    assert tree.truncated is True
    with pytest.raises(BadRequest):
        client.get_tree("o", "r", "main")  # only full SHAs, never a moving ref


def test_read_file_enforces_size_limit_and_rejects_path_tricks() -> None:
    fake = FakeGitHub()
    repo = fake.add_repo("o", "r")
    sha = repo.add_commit("main", "x", {"big.txt": "x" * 2048, "ok.txt": "fine"})
    client = fake.client()

    assert client.read_file("o", "r", sha, "ok.txt", max_bytes=100) == b"fine"
    with pytest.raises(RepositoryTooLarge):
        client.read_file("o", "r", sha, "big.txt", max_bytes=1024)
    for bad in ("../etc/passwd", "/abs", "a/../../b"):
        with pytest.raises(BadRequest):
            client.read_file("o", "r", sha, bad, max_bytes=100)
    # public content comes from the raw host, which does not consume API quota
    assert all(r.url.host == "raw.github.test" for r in fake.requests)


def test_retries_transient_failures_then_reports_upstream_error() -> None:
    attempts = {"n": 0}

    def flaky(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] < 3:
            return httpx.Response(502)
        return httpx.Response(200, json={"resources": {"core": {"limit": 60, "remaining": 1}}})

    client = GitHubClient(
        api_url=API, raw_url=RAW, transport=httpx.MockTransport(flaky), sleep=lambda _: None
    )
    assert client.access_status().rate_limit_remaining == 1

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    broken = GitHubClient(
        api_url=API, raw_url=RAW, transport=httpx.MockTransport(down), sleep=lambda _: None
    )
    with pytest.raises(UpstreamError):
        broken.get_repository("o", "r")


def test_status_codes_map_to_domain_errors() -> None:
    def respond(status: int, headers: dict[str, str] | None = None):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(status, headers=headers or {}, json={})

        return GitHubClient(api_url=API, raw_url=RAW, transport=httpx.MockTransport(handler))

    with pytest.raises(HostRateLimited):
        respond(429).get_repository("o", "r")
    with pytest.raises(HostUnauthorized):
        respond(401).get_repository("o", "r")
    with pytest.raises(HostUnauthorized):
        respond(403, {"x-ratelimit-remaining": "12"}).get_repository("o", "r")
    with pytest.raises(BadRequest):
        respond(409).list_commits("o", "r", "main")  # empty repository
    with pytest.raises(UpstreamError):
        respond(418).get_repository("o", "r")


def test_tokens_never_appear_in_error_messages() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"message": "Bad credentials"})

    client = GitHubClient(
        api_url=API, raw_url=RAW, token="ghp_SUPERSECRET", transport=httpx.MockTransport(handler)
    )
    with pytest.raises(HostUnauthorized) as exc:
        client.get_repository("o", "r")
    assert "SUPERSECRET" not in json.dumps({"m": exc.value.message, "d": exc.value.details})


def test_not_installed_lookup_is_cached_and_falls_back() -> None:
    pem, _ = _private_key_pem()
    fake = FakeGitHub()
    fake.add_repo("o", "r").add_commit("main", "x")
    client = fake.client(app_id="42", app_private_key=pem).with_app("READ")

    assert client.get_repository("o", "r").access_mode == "ANONYMOUS"
    client.list_branches("o", "r")

    lookups = [r for r in fake.requests if r.url.path == "/repos/o/r/installation"]
    assert len(lookups) == 1


def test_renamed_repository_redirect_is_followed_on_the_same_host_only() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/repos/old/name":
            return httpx.Response(301, headers={"Location": f"{API}/repositories/5"})
        if request.url.path == "/repos/evil/name":
            return httpx.Response(301, headers={"Location": "https://attacker.example/steal"})
        if request.url.path == "/repositories/5":
            return httpx.Response(
                200,
                json={
                    "id": 5,
                    "name": "new-name",
                    "owner": {"login": "new-owner"},
                    "html_url": "https://github.com/new-owner/new-name",
                    "default_branch": "main",
                    "private": False,
                    "size": 1,
                },
            )
        return httpx.Response(404)

    client = GitHubClient(
        api_url=API, raw_url=RAW, token="ghp_x", transport=httpx.MockTransport(handler)
    )
    info = client.get_repository("old", "name")
    assert (info.owner, info.name) == ("new-owner", "new-name")
    with pytest.raises(UpstreamError):
        client.get_repository("evil", "name")


def test_access_status_counts_installations_without_permissions_as_unusable() -> None:
    """The dev header used to say "GitHub App" while every read was anonymous: the only
    installation granted no permissions. The status now says how many installations can read."""
    pem, _ = _private_key_pem()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/app/installations":
            return httpx.Response(
                200,
                json=[
                    {"id": 1, "permissions": {}},
                    {"id": 2, "permissions": {"contents": "read", "metadata": "read"}},
                ],
            )
        if request.url.path == "/rate_limit":
            assert "authorization" not in request.headers  # no token: the anonymous budget
            return httpx.Response(200, json={"resources": {"core": {"limit": 60, "remaining": 60}}})
        return httpx.Response(404)

    client = GitHubClient(
        api_url=API,
        raw_url=RAW,
        app_id="42",
        app_private_key=pem,
        transport=httpx.MockTransport(handler),
    )
    status = client.access_status()
    assert (status.app_installations, status.app_installations_usable) == (2, 1)
    assert status.mode_for_public_repos == "ANONYMOUS"
    assert (status.rate_limit_remaining, status.rate_limit_limit) == (60, 60)


def test_dev_mirror_serves_only_its_owner() -> None:
    def real(request: httpx.Request) -> httpx.Response:
        assert "cloudpilot-examples" not in request.url.path
        return httpx.Response(404)

    def mirror(request: httpx.Request) -> httpx.Response:
        assert request.url.path.lower() == "/repos/cloudpilot-examples/reference-app"
        return httpx.Response(
            200,
            json={
                "id": 900001,
                "name": "reference-app",
                "owner": {"login": "cloudpilot-examples"},
                "html_url": "https://github.com/cloudpilot-examples/reference-app",
                "default_branch": "main",
                "private": False,
                "size": 1,
            },
        )

    mirror_client = GitHubClient(
        api_url="http://mirror", raw_url="http://mirror/raw", transport=httpx.MockTransport(mirror)
    )
    client = GitHubClient(
        api_url=API,
        raw_url=RAW,
        transport=httpx.MockTransport(real),
        mirror=mirror_client,
        mirror_owner="cloudpilot-examples",
    )
    assert client.get_repository("CloudPilot-Examples", "reference-app").name == "reference-app"
    with pytest.raises(RepositoryNotFound):  # any other owner goes to GitHub (404 here)
        client.get_repository("someone", "else")


def test_public_repositories_are_read_with_a_token_for_our_own_public_one() -> None:
    pem, _ = _private_key_pem()
    asked: list[dict[str, object]] = []
    installed = [404, 200]

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/repos/we/home/installation":
            return httpx.Response(installed.pop(), json={"id": 7})
        if path == "/app/installations/7/access_tokens":
            asked.append(json.loads(request.content))
            soon = "2026-01-01T01:00:00Z"
            return httpx.Response(201, json={"token": f"ghs_{len(asked)}", "expires_at": soon})
        if path == "/rate_limit":
            return httpx.Response(200, json={"resources": {"core": {"limit": 5000}}})
        return httpx.Response(200, json=[], headers={"seen": request.headers["authorization"]})

    now = [datetime(2026, 1, 1, tzinfo=UTC).timestamp()]
    client = GitHubClient(
        api_url=API,
        raw_url=RAW,
        app_id="42",
        app_private_key=pem,
        home="we/home",
        transport=httpx.MockTransport(handler),
        clock=lambda: now[0],
    )
    seen = [client._get_json("o", "r", "/x")[1:] for _ in range(2)]
    # a copy for a repository of somebody shares it; to the rest of the code it stays anonymous
    copied = client.with_app(None)
    seen.append(copied._get_json("o", "r", "/x")[1:])
    assert {(mode, answer.headers["seen"]) for mode, answer in seen} == {
        ("ANONYMOUS", "Bearer ghs_1")
    }
    # for that one repository, and to read: at home the App may see private ones too
    assert asked == [
        {"repositories": ["home"], "permissions": {"metadata": "read", "contents": "read"}}
    ]
    now[0] += 3600  # over, and the App is not there any more
    assert client._home_token() is None


def test_an_organization_that_turns_our_token_away_is_asked_without_it(tmp_path: Path) -> None:
    pem, _ = _private_key_pem()
    seen: list[tuple[str, bool]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/repos/we/home/installation":
            return httpx.Response(200, json={"id": 7})
        if path == "/app/installations/7/access_tokens":
            soon = "2026-01-01T01:00:00Z"
            return httpx.Response(201, json={"token": "ghs_1", "expires_at": soon})
        if path.endswith("/installation"):
            return httpx.Response(404)
        with_token = "authorization" in request.headers
        seen.append((path, with_token))
        if with_token:
            return httpx.Response(403, json={"message": "has an IP allow list enabled"})
        return httpx.Response(200, json=[])

    client = GitHubClient(
        api_url=API,
        raw_url=RAW,
        app_id="42",
        app_private_key=pem,
        home="we/home",
        transport=httpx.MockTransport(handler),
        clock=lambda: datetime(2026, 1, 1, tzinfo=UTC).timestamp(),
    )
    # a whole download first, then a question: the refusal is remembered
    assert client.download_archive("strict", "r", "a" * 40, tmp_path / "a", 100) == 2
    client._get_json("strict", "r", "/x")
    tarball = f"/repos/strict/r/tarball/{'a' * 40}"
    assert seen == [(tarball, True), (tarball, False), ("/x", False)]
    client._get_json("other", "r", "/y")
    assert seen[3:] == [("/y", True), ("/y", False)]


def test_a_list_of_addresses_is_explained() -> None:
    refusal = httpx.Response(403, json={"message": "has an IP allow list enabled"})
    client = GitHubClient(
        api_url=API, raw_url=RAW, transport=httpx.MockTransport(lambda _: refusal)
    )
    with pytest.raises(HostUnauthorized, match="strict lets only listed addresses in"):
        client.get_repository("strict", "r")


def test_the_app_connects_its_own_webhook(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The secret goes from our store to GitHub: no person types it, and no log shows it."""
    pem, _ = _private_key_pem()
    asked: list[tuple[str, str, dict[str, str]]] = []
    answer = 200

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"].startswith("Bearer ey")  # signed by the App
        body = json.loads(request.content) if request.content else {}
        asked.append((request.method, request.url.path, body))
        if request.method == "PATCH":
            return httpx.Response(answer, json={})
        return httpx.Response(200, json=[{"status_code": 202}, {"status_code": 401}])

    client = GitHubClient(
        api_url=API,
        raw_url=RAW,
        app_id="42",
        app_private_key=pem,
        transport=httpx.MockTransport(handler),
    )
    monkeypatch.setattr(connect, "get_github_client", lambda: client)
    monkeypatch.setattr(settings, "github_webhook_secret", None)
    assert connect.main() == 0
    monkeypatch.setattr(settings, "github_webhook_secret", "a-long-secret")
    monkeypatch.setattr(settings, "api_url", "http://localhost:8000")
    assert connect.main() == 0
    assert asked == []  # a developer's machine takes nobody's webhook

    monkeypatch.setattr(settings, "api_url", "https://pilot.example/api")
    assert connect.main() == 0
    assert asked[0] == (
        "PATCH",
        "/app/hook/config",
        {
            "url": "https://pilot.example/api/webhooks/github",
            "content_type": "json",
            "insecure_ssl": "0",
            "secret": "a-long-secret",
        },
    )
    answer = 401
    assert connect.main() == 1
    said = capsys.readouterr().out
    assert "1 of the last 2 deliveries arrived" in said
    assert "a-long-secret" not in said
