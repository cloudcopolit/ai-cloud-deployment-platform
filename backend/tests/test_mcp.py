"""The MCP server: the protocol on the wire, and what an app can and cannot do with it."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.main import app
from app.models import ApiToken, AuditLog, Deployment, TeamMember, User
from app.modules.mcp import tools, wire
from tests.deploy_world import World, build_world
from tests.factories import headers_for, make_user
from tests.fakes import FakeGitHub
from tests.test_apps import Connector

ABOUT = wire.About("cloudpilot", "CloudPilot", "1", "Read, then propose.")
TOOLS = [{"name": "look", "inputSchema": {"type": "object"}}]
META = {
    f"io.modelcontextprotocol/{key}": value
    for key, value in {
        "protocolVersion": wire.MODERN,
        "clientInfo": {"name": "test", "version": "1"},
        "clientCapabilities": {},
    }.items()
}


def ask(
    method: str | None, params: dict[str, Any] | None = None, id_: Any = 1, **headers: str
) -> wire.Answer:
    """One request, as a client from before the handshake went away would send it."""
    message: dict[str, Any] = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if id_ is not None:
        message["id"] = id_
    return wire.answer(
        json.dumps(message).encode(),
        {name.replace("_", "-"): value for name, value in headers.items()},
        about=ABOUT,
        tools=TOOLS,
        call=lambda name, given: {"content": [], "isError": False, "got": [name, given]},
    )


def modern(method: str, params: dict[str, Any] | None = None, **headers: str) -> wire.Answer:
    given = {**(params or {}), "_meta": META}
    sent = {"mcp_protocol_version": wire.MODERN, "mcp_method": method}
    if method == "tools/call":
        sent["mcp_name"] = str(given.get("name"))
    return ask(method, given, **{**sent, **headers})


def code_of(answer: wire.Answer) -> tuple[int, int]:
    assert answer.body is not None
    return answer.status, answer.body["error"]["code"]


# ───────────────────────── the wire ─────────────────────────
def test_a_client_of_the_newest_revision_needs_no_handshake() -> None:
    found = modern("server/discover").body
    assert found is not None
    result = found["result"]
    assert result["supportedVersions"][0] == wire.MODERN
    assert (result["resultType"], result["cacheScope"]) == ("complete", "public")
    assert result["ttlMs"] > 0
    assert result["_meta"]["io.modelcontextprotocol/serverInfo"]["name"] == "cloudpilot"
    listed = modern("tools/list").body
    assert listed is not None
    assert (listed["id"], listed["result"]["tools"]) == (1, TOOLS)
    called = modern("tools/call", {"name": "look", "arguments": {"a": 1}}).body
    assert called is not None
    assert called["result"]["got"] == ["look", {"a": 1}]
    assert "ttlMs" not in called["result"]


def test_a_name_in_a_header_may_be_encoded() -> None:
    params = {"name": "look"}
    assert modern("tools/call", params, mcp_name="=?base64?bG9vaw==?=").status == 200
    for wrong in ("=?base64?bG9v?=", "=?base64?%%?=", "other"):
        assert code_of(modern("tools/call", params, mcp_name=wrong)) == (400, wire.HEADERS)


def test_what_a_header_says_and_what_the_request_says_are_the_same() -> None:
    assert code_of(modern("tools/list", mcp_method="tools/call")) == (400, wire.HEADERS)
    assert code_of(modern("tools/list", mcp_protocol_version="2025-11-25")) == (400, wire.HEADERS)
    without = ask("tools/list", {"_meta": META}, mcp_method="tools/list")
    assert code_of(without) == (400, wire.HEADERS)
    only_header = ask("tools/list", mcp_protocol_version=wire.MODERN)
    assert code_of(only_header) == (400, wire.HEADERS)


def test_a_revision_nobody_knows() -> None:
    meta = {**META, "io.modelcontextprotocol/protocolVersion": "2099-01-01"}
    answer = ask("tools/list", {"_meta": meta}, mcp_protocol_version="2099-01-01")
    assert code_of(answer) == (400, wire.VERSION)
    assert answer.body is not None
    assert answer.body["error"]["data"] == {
        "supported": list(wire.SUPPORTED),
        "requested": "2099-01-01",
    }


def test_an_older_client_begins_with_a_handshake() -> None:
    for wanted, agreed in (("2025-06-18", "2025-06-18"), ("2024-11-05", "2025-11-25")):
        answer = ask("initialize", {"protocolVersion": wanted, "capabilities": {}})
        assert answer.body is not None
        assert answer.body["result"]["protocolVersion"] == agreed
        assert answer.body["result"]["instructions"] == ABOUT.instructions
    assert ask("notifications/initialized", id_=None).status == 202
    assert ask("ping").body == {"jsonrpc": "2.0", "id": 1, "result": {}}
    listed = ask("tools/list", mcp_protocol_version="2025-06-18").body
    assert listed == {"jsonrpc": "2.0", "id": 1, "result": {"tools": TOOLS}}


def test_methods_that_do_not_exist() -> None:
    assert code_of(ask("resources/list")) == (200, wire.NO_METHOD)
    assert code_of(modern("resources/list")) == (404, wire.NO_METHOD)
    assert code_of(modern("initialize")) == (404, wire.NO_METHOD)
    assert code_of(modern("ping")) == (404, wire.NO_METHOD)
    assert code_of(ask("server/discover")) == (200, wire.NO_METHOD)


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"{",
        b"\xff",
        b"[]",
        b"[" * 100_000,
        b'"x"',
        b'{"jsonrpc":"1.0","id":1,"method":"ping"}',
        b'{"jsonrpc":"2.0","id":1}',
        b'{"jsonrpc":"2.0","id":{},"method":"ping"}',
        b'{"jsonrpc":"2.0","id":true,"method":"ping"}',
        b'{"jsonrpc":"2.0","id":1,"method":"ping","params":[]}',
    ],
)
def test_what_is_no_request(body: bytes) -> None:
    answer = wire.answer(body, {}, about=ABOUT, tools=TOOLS, call=lambda *_: {})
    assert answer.status == 400
    assert answer.body is not None
    assert answer.body["error"]["code"] in (wire.PARSE, wire.INVALID)


def test_tools_that_do_not_exist() -> None:
    assert code_of(ask("tools/call", {"name": "destroy"})) == (200, wire.BAD_PARAMS)
    assert code_of(ask("tools/call", {"name": ["x"]})) == (200, wire.BAD_PARAMS)
    assert code_of(ask("tools/call", {"name": "look", "arguments": [1]})) == (200, wire.BAD_PARAMS)


# ───────────────────────── the tools ─────────────────────────
class App:
    """An app with a key, as a client of today uses it."""

    def __init__(self, world: World, key: str) -> None:
        self.world, self.key = world, key
        self.http = TestClient(app)  # no cookie, no origin

    def send(self, method: str, params: dict[str, Any] | None = None, **headers: str) -> Any:
        given = {**(params or {}), "_meta": META}
        sent = {
            "Authorization": f"Bearer {self.key}",
            "MCP-Protocol-Version": wire.MODERN,
            "Mcp-Method": method,
            **({"Mcp-Name": given["name"]} if "name" in given else {}),
            **headers,
        }
        body = {"jsonrpc": "2.0", "id": 7, "method": method, "params": given}
        return self.http.post("/mcp", json=body, headers=sent)

    def call(self, name: str, failed: bool = False, **arguments: Any) -> Any:
        answer = self.send("tools/call", {"name": name, "arguments": arguments})
        assert answer.status_code == 200, answer.text
        result = answer.json()["result"]
        assert result["isError"] is failed, result
        text = result["content"][0]["text"]
        return text if failed else json.loads(text)


@pytest.fixture
def world(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> World:
    return build_world(client, db_session, fake_github, monkeypatch)


def connected(world: World, *scopes: str) -> App:
    """Through the page of consent and with a code, as every app."""
    owner = world.db.scalars(
        select(User)
        .join(TeamMember, TeamMember.user_id == User.id)
        .where(TeamMember.team_id == world.team.id, TeamMember.role == "OWNER")
    ).one()
    person = Connector(world.client, world.db, owner, world.team)
    keys = person.exchange(person.allow(*scopes))
    return App(world, keys["access_token"])


@pytest.fixture
def place(world: World) -> str:
    return f"{world.project.name}/{world.environment.name}"


def test_without_a_key_an_app_learns_how_to_get_one(client: TestClient) -> None:
    http = TestClient(app)
    for headers in ({}, {"Authorization": "Bearer cpt_guess"}, {"Authorization": "Bearer x"}):
        answer = http.post("/mcp", json={}, headers=headers)
        assert answer.status_code == 401
        door = answer.headers["www-authenticate"]
        assert (
            f'resource_metadata="{settings.api_url}/.well-known/oauth-protected-resource"' in door
        )
        assert 'scope="read"' in door
    assert http.get("/mcp").status_code == 405
    assert http.delete("/mcp").status_code == 405


def test_a_session_in_a_browser_does_not_open_it(world: World) -> None:
    ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    assert world.client.post("/mcp", json=ping, headers=world.h).status_code == 401
    app_ = connected(world)
    elsewhere = app_.send("tools/list", Origin="https://evil.example")
    assert elsewhere.status_code == 403
    assert app_.send("tools/list", Origin=settings.frontend_url).status_code == 200


def test_the_list_says_which_tool_changes_something(world: World) -> None:
    listed = connected(world).send("tools/list").json()["result"]["tools"]
    assert [t["name"] for t in listed if not t["annotations"]["readOnlyHint"]] == ["make_plan"]
    # there is nothing here that approves, deploys at once, destroys, or shows a value
    assert not any(
        word in tool["name"]
        for tool in listed
        for word in ("approve", "destroy", "delete", "secret", "value", "reject")
    )
    for tool in listed:
        assert tool["inputSchema"]["type"] == "object"
        assert tool["inputSchema"]["additionalProperties"] is False
        assert len(tool["description"]) > 30


def test_an_app_looks_around(world: World, place: str) -> None:
    released = world.release()
    app_ = connected(world)
    [one] = app_.call("list_environments")["environments"]
    assert one["environment"] == place
    # names are found as people write them
    found = app_.call("get_environment", environment=place.upper().replace(" ", "-"))
    assert found["environment"]["name"] == world.environment.name
    assert found["page"].endswith(f"/environments/{world.environment.id}")
    short = uuid.UUID(released["id"]).hex[:8]
    listed = app_.call("list_deployments", environment=place)["deployments"]
    assert [d["id"] for d in listed] == [short]
    read = app_.call("get_deployment", environment=place, deployment=short)
    assert read["status"] == "SUCCESS"
    assert read["page"].endswith(f"/deployments/{released['id']}")
    assert app_.call("search_guide", question="connect an AWS account") == {"passages": []}
    start = datetime.now(UTC) - timedelta(hours=5)
    world.aws.numbers["CPUUtilization"] = [
        (start + timedelta(minutes=5 * n), 40.0) for n in range(50)
    ]
    series = app_.call("read_metrics", environment=place)["series"]
    assert any(s["what"] == "cpu" and s["largest"] == 40 for s in series)
    assert app_.call("get_advice", environment=place)["enough"] is False


def test_names_and_arguments_that_do_not_exist(world: World, place: str) -> None:
    app_ = connected(world)
    said = app_.call("get_environment", failed=True, environment="Nowhere/production")
    assert place in said
    assert "environment: Field required" in app_.call("get_environment", failed=True)
    said = app_.call("get_deployment", failed=True, environment=place, deployment="0" * 8)
    assert said == "This environment has no such deployment."
    said = app_.call("get_environment", failed=True, environment=place, approve=True)
    assert "Extra inputs are not permitted" in said


def test_log_lines_need_the_consent_of_the_environment(world: World, place: str) -> None:
    world.release()
    app_ = connected(world)
    assert "An admin can allow it" in app_.call("read_logs", failed=True, environment=place)
    path = f"/environments/{world.environment.id}"
    patched = world.client.patch(path, json={"assistant_logs": True}, headers=world.h)
    assert patched.status_code == 200
    assert app_.call("read_logs", environment=place)["lines"] == []


def test_a_change_becomes_a_plan_that_a_person_approves(world: World, place: str) -> None:
    released = world.release()
    wanted: dict[str, Any] = {
        "environment": place,
        "kind": "settings",
        "changes": [{"setting": "cpu", "to": "512"}, {"setting": "memory", "to": "1024"}],
        "why": "The processor is busy every evening.",
    }
    reader = connected(world)
    seen = reader.call("preview_change", **wanted)
    assert seen["monthly_after"] > seen["monthly_before"]
    # reading is not enough, and the answer says what would be
    refused = reader.send("tools/call", {"name": "make_plan", "arguments": wanted})
    assert refused.status_code == 403
    door = refused.headers["www-authenticate"]
    assert 'error="insufficient_scope"' in door
    assert 'scope="read propose"' in door

    app_ = connected(world, "read", "propose")
    made = app_.call("make_plan", **wanted)
    row = world.db.scalars(
        select(Deployment).where(Deployment.id != uuid.UUID(released["id"]))
    ).one()
    assert (made["deployment"], row.status) == (row.id.hex[:8], "QUEUED")
    assert made["page"].endswith(f"/deployments/{row.id}")
    # who did it, and with what
    log = select(AuditLog).where(AuditLog.target_id == str(row.id))
    assert {entry.actor_token for entry in world.db.scalars(log)} == {"Claude Code"}
    again = app_.call("make_plan", failed=True, **wanted)
    assert "under way" in again or "already" in again
    # a key of an app cannot approve by the ordinary way either
    approve = f"/deployments/{row.id}/approve"
    mine = {"Authorization": f"Bearer {app_.key}"}
    assert app_.http.post(approve, json={}, headers=mine).status_code == 401


def test_nonsense_becomes_no_plan(world: World, place: str) -> None:
    world.release()
    app_ = connected(world, "propose")
    wanted: dict[str, Any] = {"environment": place, "why": "Because", "kind": "settings"}
    for changes in (
        [],
        [{"setting": "cpu", "to": "a lot"}],
        [{"setting": "cpu", "to": "512", "service": "other"}],
        [{"setting": "cpu", "to": "333"}],
    ):
        app_.call("make_plan", failed=True, changes=changes, **wanted)
        app_.call("preview_change", failed=True, changes=changes, **wanted)
    app_.call("make_plan", failed=True, changes=[{"setting": "access", "to": "public"}], **wanted)
    wanted["kind"] = "go_back"
    app_.call("make_plan", failed=True, deployment="0" * 8, **wanted)
    assert len(world.db.scalars(select(Deployment)).all()) == 1


def test_a_token_of_a_person_opens_it_as_well(world: World, place: str) -> None:
    world.release()
    path = f"/teams/{world.team.id}/tokens"
    made = world.client.post(path, json={"name": "agent", "scopes": ["read"]}, headers=world.h)
    app_ = App(world, made.json()["token"])
    assert app_.call("list_environments")["environments"]
    wanted = {"environment": place, "kind": "deploy_again", "why": "Once more, please"}
    assert app_.send("tools/call", {"name": "make_plan", "arguments": wanted}).status_code == 403


def test_nobody_sees_more_through_an_app(world: World, place: str) -> None:
    world.release()
    world.environment.restricted = True
    member = make_user(world.db, "Viewer")
    world.db.add(TeamMember(team_id=world.team.id, user_id=member.id, role="VIEWER"))
    world.team.apps = True
    world.db.commit()
    made = world.client.post(
        f"/teams/{world.team.id}/tokens", json={"name": "t"}, headers=headers_for(member)
    )
    app_ = App(world, made.json()["token"])
    assert app_.call("list_environments")["environments"][0]["environment"] == place
    for tool in ("get_environment", "read_metrics", "get_advice"):
        app_.call(tool, failed=True, environment=place)


def test_a_tool_that_breaks_is_an_answer(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    app_ = connected(world)

    def breaks(*_: Any) -> Any:
        raise RuntimeError("no")

    monkeypatch.setattr(tools.overview, "read", breaks)
    assert app_.call("list_environments", failed=True) == "It could not be done right now."


def test_secrets_and_long_answers_are_cut(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    caller = tools.Caller(world.db, make_user(world.db), None)
    key = "AKIA" + "ABCDEFGHIJKLMNOP"
    tool = tools.Tool("t", "t", "t", tools.Nothing, lambda *_: {"a": key, "b": "x" * 50_000})
    monkeypatch.setitem(tools._BY_NAME, "t", tool)
    text = tools.run(caller, "t", {})["content"][0]["text"]
    assert key not in text
    assert text.endswith("(cut: ask for less)")
    assert len(text) < 41_000


def test_an_app_that_never_stops_asking(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    app_ = connected(world)
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr("app.modules.mcp.router.MOST_A_MINUTE", 2)
    answers = [app_.send("tools/list").status_code for _ in range(4)]
    assert answers[0] == 200
    assert answers[-1] == 429
    assert world.db.scalars(select(ApiToken)).one().last_used_at is not None
