"""Apps of others that a person lets in: who they are, consent, keys, and how it ends."""

import base64
import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import BadRequest
from app.jobs import housekeeping
from app.main import app
from app.models import ApiToken, AuditLog, ConnectedApp, Team, TeamMember, User
from app.modules.apps import clients
from app.modules.apps.clients import About
from tests.factories import headers_for, make_team, make_user

VERIFIER = "a" * 50
CHALLENGE = (
    base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")
)
BACK = "http://127.0.0.1:4711/callback"


class Connector:
    """An app, and the person in front of it."""

    def __init__(self, client: TestClient, db: Session, user: User, team: Team) -> None:
        self.client, self.db, self.user, self.team = client, db, user, team
        self.program = TestClient(app)  # no cookie, no origin
        self.client_id = self.register()

    def register(self, **more: Any) -> str:
        about = {"client_name": "Claude Code", "redirect_uris": [BACK], **more}
        answer = self.program.post("/oauth/register", json=about)
        assert answer.status_code == 201, answer.text
        return answer.json()["client_id"]

    def wish(self, **more: str) -> dict[str, str]:
        return {
            "response_type": "code",
            "client_id": self.client_id,
            "redirect_uri": BACK,
            "code_challenge": CHALLENGE,
            "code_challenge_method": "S256",
            "scope": "read",
            "state": "xyz",
            "resource": f"{settings.api_url}/mcp",
            **more,
        }

    def ask(self, path: str, body: Any, status: int = 200, user: User | None = None) -> Any:
        answer = self.client.post(path, json=body, headers=headers_for(user or self.user))
        assert answer.status_code == status, answer.text
        return answer.json()

    def allow(self, *scopes: str, status: int = 200, **more: Any) -> str:
        """The code the app gets."""
        user = more.pop("user", None)
        body = {
            "wish": self.wish(**more),
            "team_id": str(self.team.id),
            "scopes": list(scopes) or ["read"],
        }
        said = self.ask("/oauth/allow", body, status, user)
        if status != 200:
            return said["error"]["message"]
        parts = parse_qs(urlsplit(said["address"]).query)
        assert parts["state"] == ["xyz"]
        assert parts["iss"] == [settings.api_url]
        return parts["code"][0]

    def token(self, status: int = 200, **form: str) -> Any:
        answer = self.program.post("/oauth/token", data=form)
        assert answer.status_code == status, answer.text
        assert answer.headers["cache-control"] == "no-store"
        return answer.json()

    def exchange(self, code: str, status: int = 200, **more: str) -> Any:
        form = {
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": VERIFIER,
            "client_id": self.client_id,
            "redirect_uri": BACK,
            **more,
        }
        return self.token(status, **form)

    def refresh(self, key: str, status: int = 200, **more: str) -> Any:
        return self.token(status, grant_type="refresh_token", refresh_token=key, **more)

    def knocks(self, key: str) -> int:
        """What /mcp answers to this key."""
        ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
        headers = {"Authorization": f"Bearer {key}"}
        return self.program.post("/mcp", json=ping, headers=headers).status_code


@pytest.fixture
def connector(client: TestClient, db_session: Session) -> Connector:
    owner = make_user(db_session, "Owner")
    team = make_team(db_session, {owner: "OWNER"})
    db_session.commit()
    return Connector(client, db_session, owner, team)


# ───────────────────────── who an app is ─────────────────────────
@pytest.mark.parametrize(
    "uri",
    [
        "https://claude.ai/api/mcp/auth_callback",
        "http://localhost:3000/callback",
        "http://[::1]:3000/callback",
        "cursor://anysphere.cursor-mcp/oauth/callback",
    ],
)
def test_places_an_app_may_return_to(uri: str) -> None:
    assert clients.is_place(uri)


@pytest.mark.parametrize(
    "uri",
    [
        "http://evil.example/callback",
        "http://localhost.evil.example/callback",
        "https://user:pw@claude.ai/",
        "https://claude.ai/#x",
        "https://claude.ai:0/",
        "https://",
        "javascript:alert(1)",
        "data:text/html,x",
        "view-source:https://claude.ai",
        "https://claude.ai/\nx",
        "https://claude.ai/a b",
        "/callback",
        "https://claude.ai:99999/",
        "https://" + "a" * 1000,
    ],
)
def test_places_nobody_is_sent_to(uri: str) -> None:
    assert not clients.is_place(uri)


def test_the_port_of_a_program_on_the_same_computer_may_differ() -> None:
    client = clients.register(About(client_name="x", redirect_uris=["http://127.0.0.1/cb"]))
    assert clients.place_of(client, "http://127.0.0.1:50123/cb")
    for other in ("http://127.0.0.1:50123/other", "http://localhost/cb", "https://127.0.0.1/cb"):
        with pytest.raises(BadRequest):
            clients.place_of(client, other)
    web = clients.register(About(client_name="x", redirect_uris=["https://a.example/cb"]))
    with pytest.raises(BadRequest):
        clients.place_of(web, "https://a.example:8443/cb")


def test_a_registered_app_carries_what_it_said() -> None:
    about = About(client_name="  Bad\n\u202ename\x07 " + "x" * 80, redirect_uris=[BACK])
    client = clients.register(about)
    assert client.name.startswith("Bad name")
    assert len(client.name) == 60
    assert clients.find(client.id) == client
    for wrong in ("cpc_", "cpc_%%%", "cpc_" + "e30", client.id[:-6], "something"):
        with pytest.raises(BadRequest):
            clients.find(wrong)
    with pytest.raises(BadRequest):
        clients.register(About(client_name="x", redirect_uris=["http://evil.example/"]))
    with pytest.raises(BadRequest):
        clients.register(
            About(client_name="x", redirect_uris=["https://a.example/" + "a" * 900] * 2)
        )


PAGE = "https://app.example/oauth/client.json"


def page(answer: Callable[[httpx.Request], httpx.Response]) -> httpx.MockTransport:
    return httpx.MockTransport(answer)


def test_an_app_can_have_a_page_about_itself() -> None:
    said = {"client_id": PAGE, "client_name": "Atlas", "redirect_uris": [BACK, "javascript:1"]}
    client = clients.find(PAGE, page(lambda _: httpx.Response(200, json=said)))
    assert (client.name, client.host, client.redirect_uris) == ("Atlas", "app.example", (BACK,))


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(404),
        httpx.Response(302, headers={"Location": "http://169.254.169.254/"}),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json={"client_id": PAGE, "client_name": "x"}),
        httpx.Response(200, json={"client_id": PAGE + "2", "redirect_uris": [BACK]}),
        httpx.Response(200, content=b" " * 40_000),
    ],
)
def test_a_page_that_says_nothing_useful(answer: httpx.Response) -> None:
    with pytest.raises(BadRequest):
        clients.find(PAGE, page(lambda _: answer))


@pytest.mark.parametrize(
    "address",
    [
        "http://app.example/client.json",
        "https://app.example",
        "https://app.example/",
        "https://app.example/a/../client.json",
        "https://app.example/client.json#x",
        "https://me@app.example/client.json",
        "https://app.example/" + "a" * 600,
    ],
)
def test_addresses_that_are_never_opened(address: str) -> None:
    def never(_: httpx.Request) -> httpx.Response:
        raise AssertionError("it was opened")

    with pytest.raises(BadRequest):
        clients.find(address, page(never))


def test_a_page_inside_our_own_network_is_not_opened() -> None:
    with pytest.raises(BadRequest):
        clients.find("https://localhost/client.json")


# ───────────────────────── consent ─────────────────────────
def test_the_page_of_consent_says_who_what_and_where(connector: Connector) -> None:
    read = connector.ask("/oauth/wish", connector.wish(scope="propose something"))
    assert (read["name"], read["host"], read["goes_to"]) == ("Claude Code", None, "this computer")
    assert read["scopes"] == ["read", "propose"]
    [team] = read["teams"]
    assert (team["apps"], team["may_allow"]) == (False, True)
    refused = parse_qs(urlsplit(read["refused"]).query)
    assert refused == {"error": ["access_denied"], "state": ["xyz"], "iss": [settings.api_url]}


@pytest.mark.parametrize(
    "wrong",
    [
        {"redirect_uri": "https://evil.example/"},
        {"response_type": "token"},
        {"code_challenge_method": "plain"},
        {"code_challenge": "short"},
        {"resource": "https://other.example/mcp"},
        {"client_id": "cpc_x"},
    ],
)
def test_wishes_that_lead_nowhere(connector: Connector, wrong: dict[str, str]) -> None:
    connector.ask("/oauth/wish", connector.wish(**wrong), 400)
    connector.allow(status=400, **wrong)
    assert connector.db.scalar(select(ConnectedApp)) is None


def test_an_app_gets_an_hour_and_then_the_next(connector: Connector) -> None:
    keys = connector.exchange(connector.allow("read", "propose"))
    assert (keys["token_type"], keys["expires_in"], keys["scope"]) == (
        "Bearer",
        3600,
        "propose read",
    )
    assert connector.knocks(keys["access_token"]) == 200
    # the person let it in there and nowhere else
    mine = {"Authorization": f"Bearer {keys['access_token']}"}
    assert connector.program.get("/teams", headers=mine).status_code == 401
    more = connector.refresh(keys["refresh_token"], client_id=connector.client_id)
    assert more["refresh_token"] != keys["refresh_token"]
    assert connector.knocks(more["access_token"]) == 200

    listed = connector.client.get(
        f"/teams/{connector.team.id}/apps", headers=headers_for(connector.user)
    ).json()
    assert listed["address"] == f"{settings.api_url}/mcp"
    [one] = listed["apps"]
    assert (one["name"], one["goes_to"], one["scopes"]) == (
        "Claude Code",
        "this computer",
        ["propose", "read"],
    )
    # it is no token of a person, and does not stand among them
    path = f"/teams/{connector.team.id}/tokens"
    assert connector.client.get(path, headers=headers_for(connector.user)).json() == []
    actions = connector.db.scalars(select(AuditLog.action).order_by(AuditLog.created_at)).all()
    assert [a for a in actions if "APP" in a] == ["APPS_TURNED_ON", "APP_CONNECTED"]


def test_a_code_works_once_and_a_second_time_ends_everything(connector: Connector) -> None:
    code = connector.allow()
    keys = connector.exchange(code)
    assert connector.exchange(code, 400)["error"] == "invalid_grant"
    assert connector.knocks(keys["access_token"]) == 401
    connector.refresh(keys["refresh_token"], 400)


@pytest.mark.parametrize(
    "wrong",
    [
        {"code_verifier": "b" * 50},
        {"code_verifier": "short"},
        {"client_id": "cpc_other"},
        {"redirect_uri": "http://127.0.0.1:1/callback"},
        {"code": "cpo_guess"},
        {"grant_type": "password"},
    ],
)
def test_a_code_in_the_wrong_hands(connector: Connector, wrong: dict[str, str]) -> None:
    code = connector.allow()
    form: dict[str, Any] = {"code": code, "status": 400, **wrong}
    connector.exchange(**form)


def test_a_code_lives_for_a_minute(connector: Connector) -> None:
    code = connector.allow()
    connector.db.execute(
        update(ConnectedApp).values(code_until=datetime.now(UTC) - timedelta(seconds=1))
    )
    connector.db.commit()
    connector.exchange(code, 400)
    listed = connector.client.get(
        f"/teams/{connector.team.id}/apps", headers=headers_for(connector.user)
    ).json()
    assert listed["apps"] == []


def test_a_copied_refresh_key_ends_the_connection(connector: Connector) -> None:
    keys = connector.exchange(connector.allow())
    first = keys["refresh_token"]
    # an answer that got lost on the way: the app asks again at once
    connector.refresh(first)
    second = connector.refresh(first)
    connector.db.execute(
        update(ConnectedApp).values(refreshed_at=datetime.now(UTC) - timedelta(minutes=5))
    )
    connector.db.commit()
    row = connector.db.scalars(select(ConnectedApp)).one()
    assert row.refresh_before is not None
    third = connector.refresh(second["refresh_token"])
    connector.db.execute(
        update(ConnectedApp).values(refreshed_at=datetime.now(UTC) - timedelta(minutes=5))
    )
    connector.db.commit()
    connector.refresh(second["refresh_token"], 400)
    assert connector.knocks(third["access_token"]) == 401
    connector.refresh(third["refresh_token"], 400)
    connector.refresh("cpr_guess", 400)


def test_a_connection_ends_when_nobody_uses_it(connector: Connector) -> None:
    keys = connector.exchange(connector.allow())
    past = datetime.now(UTC) - timedelta(days=101)
    connector.db.execute(update(ConnectedApp).values(expires_at=past))
    connector.db.commit()
    connector.refresh(keys["refresh_token"], 400)
    connector.db.execute(update(ApiToken).values(expires_at=past))
    connector.db.commit()
    gone = housekeeping.tidy(connector.db)
    assert (gone["api_tokens"], gone["connected_apps"]) == (1, 1)


# ───────────────────────── who decides, and the end ─────────────────────────
def test_members_only_where_an_admin_allowed_it(connector: Connector) -> None:
    db = connector.db
    member = make_user(db, "Member")
    db.add(TeamMember(team_id=connector.team.id, user_id=member.id, role="DEVELOPER"))
    db.commit()
    assert "admin" in connector.allow(status=403, user=member)
    path = f"/teams/{connector.team.id}"
    owner = headers_for(connector.user)
    assert connector.client.patch(path, json={"apps": True}, headers=owner).json()["apps"] is True
    keys = connector.exchange(connector.allow(user=member))
    assert connector.knocks(keys["access_token"]) == 200
    # off again: every app of a member stops, without being removed
    connector.client.patch(path, json={"apps": False}, headers=owner)
    assert connector.knocks(keys["access_token"]) == 403
    connector.client.patch(path, json={"apps": True}, headers=owner)
    # a member sees their own, an owner all of them, and either may end it
    mine = connector.exchange(connector.allow())
    apps = f"{path}/apps"
    assert len(connector.client.get(apps, headers=headers_for(member)).json()["apps"]) == 1
    listed = connector.client.get(apps, headers=owner).json()["apps"]
    names = {connector.user.name, member.name}
    assert {one["user_name"] for one in listed} == names
    ids = {one["user_name"]: one["id"] for one in listed}
    hers = connector.client.delete(
        f"{apps}/{ids[connector.user.name]}", headers=headers_for(member)
    )
    assert hers.status_code == 404
    assert connector.client.delete(f"{apps}/{ids[member.name]}", headers=owner).status_code == 204
    assert connector.knocks(keys["access_token"]) == 401
    assert connector.knocks(mine["access_token"]) == 200


def test_a_person_who_leaves_takes_their_apps_along(connector: Connector) -> None:
    db = connector.db
    member = make_user(db, "Member")
    db.add(TeamMember(team_id=connector.team.id, user_id=member.id, role="ADMIN"))
    db.commit()
    keys = connector.exchange(connector.allow(user=member))
    path = f"/teams/{connector.team.id}/members/{member.id}"
    assert connector.client.delete(path, headers=headers_for(connector.user)).status_code == 204
    assert connector.knocks(keys["access_token"]) == 401
    connector.refresh(keys["refresh_token"], 400)


def test_an_app_can_say_that_it_is_done(connector: Connector) -> None:
    keys = connector.exchange(connector.allow())
    assert connector.program.post("/oauth/revoke", data={"token": "cpr_guess"}).json() == {}
    connector.program.post("/oauth/revoke", data={"token": keys["access_token"]})
    assert connector.knocks(keys["access_token"]) == 401
    keys = connector.exchange(connector.allow())
    connector.program.post("/oauth/revoke", data={"token": keys["refresh_token"]})
    connector.refresh(keys["refresh_token"], 400)


def test_only_a_person_in_their_browser_lets_an_app_in(connector: Connector) -> None:
    owner = headers_for(connector.user)
    path = f"/teams/{connector.team.id}/tokens"
    token = connector.client.post(path, json={"name": "t"}, headers=owner).json()["token"]
    mine = {"Authorization": f"Bearer {token}"}
    answer = connector.program.post("/oauth/wish", json=connector.wish(), headers=mine)
    assert answer.status_code == 403
    stranger = make_user(connector.db, "Stranger")
    connector.db.commit()
    connector.allow(status=404, user=stranger)


def test_what_programs_read_first(client: TestClient) -> None:
    for path in ("oauth-protected-resource", "oauth-protected-resource/mcp"):
        said = client.get(f"/.well-known/{path}").json()
        assert said["resource"] == f"{settings.api_url}/mcp"
        assert said["authorization_servers"] == [settings.api_url]
    said = client.get("/.well-known/oauth-authorization-server/api").json()
    assert said["issuer"] == settings.api_url
    assert said["authorization_endpoint"] == f"{settings.frontend_url}/connect-app"
    assert said["code_challenge_methods_supported"] == ["S256"]
    assert said["client_id_metadata_document_supported"] is True
    assert json.dumps(said)
