"""The operations console (ADR-057): who gets in, what each role may do, and what nobody may. All
requests run with the database role of the console, so a query for a secret fails here too."""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.deploy import delivery as runner_side
from app.deploy import jobs
from app.models import (
    AiCall,
    Approval,
    AuditLog,
    Delivery,
    Deployment,
    RepositoryAnalysis,
    StaffAuditLog,
    StaffSession,
    StaffUser,
    Subscription,
    Team,
)
from app.modules.delivery.progress import now
from app.ops import github_org, grants, staff
from app.ops.grants import statements
from app.ops.main import app as ops_app
from app.ops.record import first_changed
from app.ops.router import router
from app.ops.session import COOKIE, sign_in
from app.ops.settings import ops_settings
from tests.deploy_world import World, build_world
from tests.factories import headers_for, make_project, make_team, make_user
from tests.fakes import FakeGitHub

ROLE = "cloudpilot_ops_test"
CONSOLE = {"Origin": ops_settings.url}
WHY = {"reason": "Ticket 4711"}


# ───────────────────────── the console, as its staff use it ─────────────────────────
class Console:
    """Somebody of the staff who is signed in."""

    def __init__(self, db: Session, role: str, login: str) -> None:
        self.person = StaffUser(id=uuid.uuid4(), github_login=login, role=role)
        db.add(self.person)
        db.commit()
        key = sign_in(db, github_org.Person(uuid.uuid4().hex, login, login.title()), "192.0.2.1")
        self.client = TestClient(ops_app, headers=CONSOLE, cookies={COOKIE: key})

    def ask(self, method: str, path: str, status: int, **body: Any) -> Any:
        response = self.client.request(method, f"/ops/v1{path}", json=body or None)
        assert response.status_code == status, response.text
        return response.json() if response.content else None

    def get(self, path: str, status: int = 200) -> Any:
        return self.ask("GET", path, status)

    def post(self, path: str, status: int = 204, **body: Any) -> Any:
        return self.ask("POST", path, status, **(WHY | body))


Hire = Callable[..., Console]


@pytest.fixture
def ops(db_session: Session) -> Iterator[None]:
    """Requests get a session of their own, on the test's connection and as the console's role."""
    db_session.execute(text(f"CREATE ROLE {ROLE}"))
    for statement in statements(ROLE):
        db_session.execute(text(statement))
    db_session.commit()

    def as_console() -> Iterator[Session]:
        db_session.commit()
        with Session(
            bind=db_session.connection(),
            join_transaction_mode="create_savepoint",
            autoflush=False,
            expire_on_commit=False,
        ) as session:
            session.execute(text(f"SET ROLE {ROLE}"))
            assert session.scalar(text("SELECT current_user")) == ROLE
            try:
                yield session
            finally:
                session.rollback()
                session.execute(text("RESET ROLE"))
                session.commit()
        db_session.commit()
        db_session.expire_all()

    ops_app.dependency_overrides[get_db] = as_console
    yield
    ops_app.dependency_overrides.clear()


@pytest.fixture
def hire(db_session: Session, ops: None) -> Hire:
    def new(role: str = "SUPERADMIN", login: str = "") -> Console:
        return Console(db_session, role, login or f"{role.lower()}-{uuid.uuid4().hex[:6]}")

    return new


@pytest.fixture
def world(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> World:
    return build_world(client, db_session, fake_github, monkeypatch)


# ───────────────────────── getting in ─────────────────────────
@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """What GitHub answers about the person who signs in."""
    answers: dict[str, Any] = {
        "user": {"id": 77, "login": "Mona", "name": "Mona", "two_factor_authentication": True},
        "member": (200, {"state": "active"}),
    }

    def handle(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer gho_for_this_only"
        if request.url.path == "/user":
            return httpx.Response(200, json=answers["user"])
        assert request.url.path == "/user/memberships/orgs/cloudpilot-staff"
        status, body = answers["member"]
        return httpx.Response(status, json=body)

    def exchange(url: str, **kwargs: Any) -> httpx.Response:
        assert kwargs["data"]["client_secret"] == "ops-client-secret"
        return httpx.Response(
            200, json={"access_token": "gho_for_this_only"}, request=httpx.Request("POST", url)
        )

    real = httpx.Client
    monkeypatch.setattr(github_org.httpx, "post", exchange)
    monkeypatch.setattr(
        github_org.httpx,
        "Client",
        lambda **kwargs: real(transport=httpx.MockTransport(handle), **kwargs),
    )
    return answers


def go_through_github(browser: TestClient) -> str:
    """Where somebody lands after signing in with GitHub."""
    started = browser.get("/ops/v1/auth/login", follow_redirects=False)
    asked = parse_qs(urlsplit(started.headers["location"]).query)
    assert asked["scope"] == ["read:user read:org"]
    assert asked["redirect_uri"] == ["http://localhost:3200/api/auth/callback"]
    ended = browser.get(
        "/ops/v1/auth/callback",
        params={"code": "c", "state": asked["state"][0]},
        follow_redirects=False,
    )
    return str(ended.headers["location"])


def test_staff_sign_in_with_github(ops: None, github: dict[str, Any], db_session: Session) -> None:
    browser = TestClient(ops_app, headers=CONSOLE)
    assert go_through_github(browser) == "http://localhost:3200/login?error=not_staff"
    assert browser.get("/ops/v1/me").status_code == 401

    assert staff_added("mona", "ENGINEER", db_session)
    assert go_through_github(browser) == "http://localhost:3200/"
    me = browser.get("/ops/v1/me").json()
    assert (me["login"], me["role"]) == ("mona", "ENGINEER")
    # the name can move to somebody else on GitHub; the person is known by the number now
    github["user"] = {**github["user"], "id": 78}
    assert go_through_github(browser).endswith("error=not_staff")

    assert browser.post("/ops/v1/auth/logout").status_code == 204
    assert browser.get("/ops/v1/me").status_code == 401


def staff_added(login: str, role: str, db: Session) -> StaffUser:
    staff._set_role(db, None, login, role, "On the server.")
    db.commit()
    return db.scalars(select(StaffUser).where(StaffUser.github_login == login)).one()


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"member": (404, {})}, "not_a_member"),
        ({"member": (200, {"state": "pending"})}, "not_a_member"),
        ({"member": (403, {})}, "app_not_allowed"),
        ({"user": {"id": 77, "login": "mona", "two_factor_authentication": False}}, "two_factor"),
        # an answer without the field is not a yes
        ({"user": {"id": 77, "login": "mona"}}, "two_factor"),
    ],
)
def test_being_on_the_list_is_not_enough(
    ops: None, github: dict[str, Any], db_session: Session, change: dict[str, Any], why: str
) -> None:
    staff_added("mona", "SUPERADMIN", db_session)
    github.update(change)
    browser = TestClient(ops_app, headers=CONSOLE)
    assert go_through_github(browser) == f"http://localhost:3200/login?error={why}"
    assert browser.get("/ops/v1/me").status_code == 401


def test_the_way_back_from_github_has_to_be_the_one_that_started(ops: None) -> None:
    browser = TestClient(ops_app, headers=CONSOLE)
    for parameters in ({}, {"code": "c"}, {"code": "c", "state": "made-up"}):
        ended = browser.get("/ops/v1/auth/callback", params=parameters, follow_redirects=False)
        assert ended.headers["location"].endswith("/login?error=github_failed")


def test_a_session_ends(hire: Hire, db_session: Session) -> None:
    boss, person = hire(), hire("SUPPORT")
    person.get("/me")
    session = db_session.scalars(
        select(StaffSession).where(StaffSession.staff_id == person.person.id)
    ).one()
    session.used_at = datetime.now(UTC) - timedelta(minutes=61)
    db_session.commit()
    person.get("/me", 401)
    session.used_at = datetime.now(UTC)
    session.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db_session.commit()
    person.get("/me", 401)
    session.expires_at = datetime.now(UTC) + timedelta(hours=1)
    db_session.commit()
    person.get("/me")
    # removing somebody ends it with their next click
    boss.post(f"/staff/{person.person.id}/remove")
    person.get("/me", 401)


def test_customers_and_other_origins_get_nowhere(
    hire: Hire, client: TestClient, db_session: Session
) -> None:
    owner = make_user(db_session, "Owner")
    team = make_team(db_session, {owner: "OWNER"})
    outside = TestClient(ops_app, headers=headers_for(owner))
    assert outside.get("/ops/v1/customers").status_code == 401
    assert client.get("/ops/v1/customers", headers=headers_for(owner)).status_code == 404

    boss = hire()
    for headers in ({"Origin": "http://localhost:3000"}, headers_for(owner)):
        foreign = TestClient(ops_app, headers=headers, cookies=boss.client.cookies)
        answer = foreign.post(f"/ops/v1/customers/{team.id}/pause", json=WHY)
        assert (answer.status_code, answer.json()["error"]["code"]) == (403, "INVALID_ORIGIN")


# ───────────────────────── who may do what ─────────────────────────
OPEN_ROUTES = {"/ops/v1/auth/login", "/ops/v1/auth/callback", "/ops/v1/auth/logout"}
# permission -> routes; a new route has to be put here, or the test below fails
ROUTES: dict[str, list[str]] = {
    "": ["GET /me", "GET /changes"],
    "platform": ["GET /overview", "GET /ai", "GET /switches"],
    "switches": ["PUT /switches/ai"],
    "customers": ["GET /customers", "GET /customers/{id}"],
    "limits": ["POST /customers/{id}/limits", "POST /customers/{id}/limits/max_projects/end"],
    "pause": ["POST /customers/{id}/pause", "POST /customers/{id}/resume"],
    "work": ["GET /servers", "GET /work", "GET /work/analysis/{id}"],
    "work.act": ["POST /work/analysis/{id}/stop", "POST /work/analysis/{id}/retry"],
    "staff": [
        "GET /staff",
        "POST /staff",
        "POST /staff/{id}/role",
        "POST /staff/{id}/remove",
        "GET /log",
        "GET /log/check",
    ],
}
BODIES: dict[str, dict[str, Any]] = {
    "PUT /switches/ai": {"on": True},
    "POST /staff": {"login": "somebody", "role": "SUPPORT"},
    "POST /staff/{id}/role": {"role": "BILLING"},
    "POST /customers/{id}/limits": {"key": "max_projects", "value": 3, "days": 7},
}
MAY = {
    "SUPPORT": {"", "platform", "customers", "work", "work.act"},
    "BILLING": {"", "platform", "customers", "limits"},
    "ENGINEER": {"", "platform", "switches", "customers", "work", "work.act"},
    "SUPERADMIN": set(ROUTES),
}


def test_every_route_is_in_the_table() -> None:
    def shape(route: str) -> str:
        return re.sub(r"\{\w+\}|(?<=/work/)analysis|(?<=/switches/)ai|max_projects", "*", route)

    routes = {
        shape(f"{method} {route.path.removeprefix('/ops/v1')}")
        for route in router.routes
        if isinstance(route, APIRoute) and route.path not in OPEN_ROUTES
        for method in route.methods or ()
    }
    listed = {shape(route) for group in ROUTES.values() for route in group}
    assert routes == listed | {"POST /changes/*/decision"}  # depends on the kind of change


@pytest.mark.parametrize("role", MAY)
def test_each_role_does_what_the_table_says(hire: Hire, role: str) -> None:
    person = hire(role)
    nobody = TestClient(ops_app, headers=CONSOLE)
    for permission, routes in ROUTES.items():
        for route in routes:
            method, path = route.split(" ")
            address = f"/ops/v1{path.replace('{id}', str(uuid.uuid4()))}"
            body = None if method == "GET" else WHY | BODIES.get(route, {})
            assert nobody.request(method, address, json=body).status_code == 401, route
            status = person.client.request(method, address, json=body).status_code
            if permission in MAY[role]:
                assert status in {200, 204, 404}, (route, status)
            else:
                assert status == 403, (route, status)


def test_the_role_in_the_database_cannot_read_secrets_or_approve(
    hire: Hire, world: World, db_session: Session
) -> None:
    db_session.commit()
    connection = db_session.connection()
    forbidden = [
        "SELECT sealed_value FROM environment_variables",
        "SELECT name FROM environment_variables",
        "SELECT token_hash FROM api_tokens",
        "SELECT external_id FROM aws_accounts",
        "SELECT config FROM deployments",
        "SELECT output_data FROM deployment_steps",
        "SELECT analysis_data FROM repository_analyses",
        "SELECT architecture_data FROM architecture_versions",
        "SELECT details FROM audit_logs",
        "UPDATE deployments SET status = 'APPLY_QUEUED'",
        "UPDATE environments SET protected = false",
        "UPDATE team_members SET role = 'OWNER'",
        "INSERT INTO approvals (id) VALUES (gen_random_uuid())",
        "UPDATE approvals SET status = 'APPROVED'",
        "UPDATE staff_audit_logs SET reason = 'nothing'",
        "DELETE FROM staff_audit_logs",
        "DELETE FROM audit_logs",
    ]
    for statement in forbidden:
        savepoint = connection.begin_nested()
        connection.execute(text(f"SET ROLE {ROLE}"))
        with pytest.raises(DBAPIError, match="permission denied"):
            connection.execute(text(statement))
        savepoint.rollback()


def test_a_role_name_is_only_a_name() -> None:
    with pytest.raises(ValueError, match="small letters"):
        statements("ops; DROP TABLE teams")


# ───────────────────────── customers ─────────────────────────
def test_support_finds_a_team_and_the_look_is_noted_once(
    hire: Hire, world: World, db_session: Session
) -> None:
    world.release()
    support = hire("SUPPORT")
    email = str(world.owner.email)
    for words in (world.team.name, email, email.upper()):
        found = support.get(f"/customers?search={words}")["customers"]
        assert [row["name"] for row in found] == [world.team.name]
    assert found[0] | {"created_at": "", "last_work_at": ""} == {
        "id": str(world.team.id),
        "name": world.team.name,
        "created_at": "",
        "plan": "Test plan",
        "paused": False,
        "members": 1,
        "projects": 1,
        "live_environments": 1,
        "last_work_at": "",
    }
    assert support.get("/customers?search=%25nobody_")["customers"] == []

    for _ in range(2):
        team = support.get(f"/customers/{world.team.id}")
    assert [person["email"] for person in team["members"]] == [email]
    assert {(c["kind"], c["name"]) for c in team["connections"]} >= {("aws", "333888905249")}
    [environment] = team["environments"]
    assert (environment["place"], environment["status"]) == ("AWS 333888905249", "SUCCESS")
    assert environment["monthly_usd"] > 0
    looks = db_session.scalars(
        select(StaffAuditLog).where(StaffAuditLog.action == "CUSTOMER_OPENED")
    ).all()
    assert [(look.staff_id, look.team_id) for look in looks] == [(support.person.id, world.team.id)]
    support.get(f"/customers/{uuid.uuid4()}", 404)


def test_teams_come_in_pages(hire: Hire, db_session: Session) -> None:
    person = make_user(db_session)
    names = [make_team(db_session, {person: "OWNER"}, name="Paged").name for _ in range(53)]
    db_session.commit()
    support = hire("SUPPORT")
    first = support.get("/customers?search=Paged")
    second = support.get(f"/customers?search=Paged&before={first['next'].replace('+', '%2B')}")
    assert second["next"] is None
    listed = [row["name"] for row in first["customers"] + second["customers"]]
    assert sorted(listed) == sorted(names)
    support.get("/customers?before=yesterday", 400)


def test_a_paused_team_can_look_and_tidy_up_and_knows_why(
    hire: Hire, world: World, db_session: Session
) -> None:
    live = world.release()
    boss = hire()
    assert boss.post(f"/customers/{world.team.id}/pause", 200) == {"done": True, "change_id": None}
    boss.post(f"/customers/{world.team.id}/pause", 409)

    refused = world.deploy(status=403)["error"]
    assert "Ticket 4711" in refused["message"]
    assert refused["details"] == {"paused": True}
    assert world.get("/teams")[0]["paused_reason"] == "Ticket 4711"
    assert world.get(f"/deployments/{live['id']}")["status"] == "SUCCESS"
    # what costs them money can always go
    world.post(f"/environments/{world.environment.id}/destroy", {"confirm": "dev"})
    assert world.run("destroy") == "DESTROYED"

    entry = db_session.scalars(select(AuditLog).where(AuditLog.action == "STAFF_TEAM_PAUSED")).one()
    assert entry.details == {"by": "CloudPilot staff", "reason": "Ticket 4711"}
    boss.post(f"/customers/{world.team.id}/resume")
    boss.post(f"/customers/{world.team.id}/resume", 409)
    world.deploy()


def test_pausing_a_team_that_pays_takes_two(hire: Hire, world: World, db_session: Session) -> None:
    db_session.execute(
        update(Subscription)
        .where(Subscription.team_id == world.team.id)
        .values(price_at_subscription=Decimal("29.00"))
    )
    first, second, support = hire(), hire(), hire("SUPPORT")
    asked = first.post(f"/customers/{world.team.id}/pause", 200)
    assert asked["done"] is False
    first.post(f"/customers/{world.team.id}/pause", 409)  # it waits already
    decision = f"/changes/{asked['change_id']}/decision"
    first.ask("POST", decision, 403, agree=True)
    support.ask("POST", decision, 403, agree=True)
    assert [(c["text"], c["may_decide"]) for c in first.get("/changes")] == [
        (f"Pause the paying team {world.team.name}", False)
    ]
    assert second.get("/changes")[0]["may_decide"] is True
    second.ask("POST", decision, 204, agree=True)
    second.ask("POST", decision, 409, agree=True)
    assert db_session.get_one(Team, world.team.id).paused_reason == "Ticket 4711"
    world.deploy(status=403)


def test_a_change_can_be_refused_or_come_too_late(hire: Hire, db_session: Session) -> None:
    first, second, person = hire(), hire(), hire("SUPPORT")
    role = f"/staff/{person.person.id}/role"
    refused = first.post(role, 200, role="SUPERADMIN")["change_id"]
    second.ask("POST", f"/changes/{refused}/decision", 204, agree=False)
    late = first.post(role, 200, role="SUPERADMIN")["change_id"]
    db_session.execute(text("UPDATE staff_changes SET expires_at = now() WHERE status = 'WAITING'"))
    second.ask("POST", f"/changes/{late}/decision", 409, agree=True)
    assert {c["status"] for c in second.get("/changes")} == {"REFUSED", "EXPIRED"}
    assert person.get("/me")["role"] == "SUPPORT"
    second.ask("POST", f"/changes/{uuid.uuid4()}/decision", 404, agree=True)


def test_another_limit_for_a_while(hire: Hire, client: TestClient, db_session: Session) -> None:
    owner = make_user(db_session, "Owner")
    team = make_team(db_session, {owner: "OWNER"}, max_projects=1)
    make_project(db_session, team)
    db_session.commit()
    billing = hire("BILLING")

    def create(name: str) -> int:
        path = f"/teams/{team.id}/projects"
        return client.post(path, json={"name": name}, headers=headers_for(owner)).status_code

    assert create("two") == 403
    path = f"/customers/{team.id}/limits"
    billing.post(path, key="max_projects", value=5, days=7)
    billing.post(path, key="max_projects", value=2, days=7)  # replaces the one before
    assert (create("two"), create("three")) == (201, 403)
    limits = {row["key"]: row for row in billing.get(f"/customers/{team.id}")["limits"]}
    assert limits["max_projects"] | {"until": ""} == {
        "key": "max_projects",
        "plan": 1,
        "override": 2,
        "until": "",
        "used": 2,
    }
    billing.post(f"{path}/max_projects/end")
    billing.post(f"{path}/max_projects/end", 404)
    assert create("three") == 403
    billing.post(path, 400, key="max_moons", value=5, days=7)


# ───────────────────────── work ─────────────────────────
def test_support_reads_a_failed_deployment_and_has_it_planned_again(
    hire: Hire, world: World, db_session: Session
) -> None:
    created = world.deploy()
    db_session.execute(
        update(Deployment)
        .where(Deployment.id == uuid.UUID(created["id"]))
        .values(status="FETCHING_SOURCE", heartbeat_at=now() - timedelta(hours=1))
    )
    support = hire("SUPPORT")
    [stuck] = support.get("/work?kind=deployment&state=running")
    assert (stuck["stuck"], stuck["can_stop"], stuck["can_retry"]) == (True, True, False)
    assert support.get("/overview")["queues"][1]["stuck"] == 1
    jobs.sweep(db_session)

    [failed] = support.get("/work?kind=deployment&state=failed")
    path = f"/work/deployment/{created['id']}"
    read = support.get(path)
    assert read["work"] == failed
    assert (failed["error_code"], failed["can_retry"]) == ("RUNNER_LOST", True)
    assert read["asked_by"] == world.owner.name
    assert read["place"] == "AWS 333888905249"
    assert "SOURCE" in [step["name"] for step in read["steps"]]

    support.post(f"{path}/retry")
    support.post(f"{path}/retry", 409)  # it is on its way
    assert runner_side.replan_next(db_session)
    assert not runner_side.replan_next(db_session)
    [again] = support.get("/work?kind=deployment&state=waiting")
    assert again["id"] != created["id"]
    assert world.run("source") == "QUEUED"
    assert world.run("plan") == "AWAITING_APPROVAL"  # the customer decides, as always
    assert db_session.scalars(select(Approval)).all() == []
    world.approve(again["id"])
    assert world.run("apply") == "VERIFY_QUEUED"
    told = db_session.scalars(
        select(AuditLog).where(AuditLog.action == "STAFF_DEPLOYMENT_RETRIED")
    ).one()
    assert told.details["reason"] == "Ticket 4711"


def test_planning_again_gives_way_to_what_the_customer_does(
    hire: Hire, world: World, db_session: Session
) -> None:
    failed = world.deploy()
    db_session.execute(
        update(Deployment)
        .where(Deployment.id == uuid.UUID(failed["id"]))
        .values(status="FAILED", completed_at=now())
    )
    hire("SUPPORT").post(f"/work/deployment/{failed['id']}/retry")
    world.deploy()  # meanwhile the customer helped themselves
    assert runner_side.replan_next(db_session)
    entry = db_session.scalars(
        select(AuditLog).where(AuditLog.action == "STAFF_DEPLOYMENT_NOT_RETRIED")
    ).one()
    assert "under way" in entry.details["reason"]


def test_what_changed_something_already_is_the_customers(
    hire: Hire, world: World, db_session: Session
) -> None:
    live = world.release()
    db_session.execute(
        update(Deployment).where(Deployment.id == uuid.UUID(live["id"])).values(status="FAILED")
    )
    support = hire("SUPPORT")
    [row] = support.get("/work?kind=deployment&state=failed")
    assert (row["can_stop"], row["can_retry"]) == (False, False)
    # what the customer finds in their CloudTrail, by name
    sessions = support.get(f"/work/deployment/{live['id']}")["sessions"]
    assert [name.rsplit("-", 2)[1] for name in sessions] == ["plan", "apply"]
    support.post(f"/work/deployment/{live['id']}/retry", 409)
    support.post(f"/work/deployment/{live['id']}/stop", 409)
    support.get(f"/work/deployment/{uuid.uuid4()}", 404)


def test_stopping_what_waits(hire: Hire, world: World, db_session: Session) -> None:
    waiting = world.deploy()
    analysis = db_session.scalars(select(RepositoryAnalysis)).one()
    again = RepositoryAnalysis(
        repository_id=analysis.repository_id, commit_id=analysis.commit_id, status="QUEUED"
    )
    db_session.add(again)
    db_session.commit()
    support = hire("SUPPORT")
    support.post(f"/work/deployment/{waiting['id']}/stop")
    support.post(f"/work/analysis/{again.id}/stop")
    from app.jobs import queue

    assert jobs.claim(db_session, "test", {}) is None
    assert jobs.sweep(db_session) == 1
    assert queue.sweep(db_session).cancelled == 1
    stopped = world.get(f"/deployments/{waiting['id']}")
    assert (stopped["status"], stopped["error_code"]) == ("CANCELLED", "CANCELLED")
    support.post(f"/work/deployment/{waiting['id']}/stop", 409)

    again.status = "FAILED"
    db_session.commit()
    support.post(f"/work/analysis/{again.id}/retry")
    newest = db_session.scalars(
        select(RepositoryAnalysis).where(RepositoryAnalysis.status == "QUEUED")
    ).one()
    assert newest.commit_id == analysis.commit_id
    read = support.get(f"/work/analysis/{analysis.id}")
    assert read["steps"]
    assert "analysis_data" not in str(read)


# ───────────────────────── switches ─────────────────────────
def test_a_part_can_be_off_for_all_but_some(hire: Hire, world: World, db_session: Session) -> None:
    engineer = hire("ENGINEER")
    other = make_team(db_session, {make_user(db_session): "OWNER"})
    off = {"on": False, "note": "We look into a problem with AWS.", **WHY}
    engineer.ask("PUT", "/switches/deployments", 204, **off, except_teams=[str(other.id)])
    refused = world.deploy(status=503)["error"]
    assert refused["message"].endswith("We look into a problem with AWS.")
    [shown] = [s for s in engineer.get("/switches") if s["key"] == "deployments"]
    assert (shown["on"], shown["except_teams"][0]["name"]) == (False, other.name)
    assert engineer.get("/overview")["switched_off"] == ["deployments"]

    engineer.ask("PUT", "/switches/deployments", 204, **off, except_teams=[str(world.team.id)])
    created = world.deploy()
    assert world.run("source") == "QUEUED"
    assert world.run("plan") == "AWAITING_APPROVAL"
    engineer.ask("PUT", "/switches/deployments", 204, **off)
    plan_hash = world.get(f"/deployments/{created['id']}")["plan_hash"]
    path = f"/deployments/{created['id']}/approve"
    world.post(path, {"decision": "APPROVED", "plan_hash": plan_hash}, 503)
    engineer.ask("PUT", "/switches/deployments", 400, **off, except_teams=[str(uuid.uuid4())])
    engineer.ask("PUT", "/switches/moons", 422, **off)

    engineer.ask("PUT", "/switches/analysis", 204, **off)
    [analysis] = db_session.scalars(select(RepositoryAnalysis)).all()
    world.post(f"/repositories/{analysis.repository_id}/analyses", {}, 503)


def test_automatic_deliveries_wait_and_paused_teams_get_none(
    hire: Hire, world: World, db_session: Session
) -> None:
    analysis = db_session.scalars(select(RepositoryAnalysis)).one()
    delivery = Delivery(
        environment_id=world.environment.id,
        repository_id=analysis.repository_id,
        commit_id=analysis.commit_id,
        analysis_id=analysis.id,
        branch_name="main",
        status="READY",
        next_at=now(),
    )
    db_session.add(delivery)
    db_session.commit()
    boss = hire()
    boss.ask("PUT", "/switches/delivery", 204, on=False, **WHY)
    assert runner_side.start_next(db_session)
    assert (delivery.status, delivery.reason) == (
        "READY",
        "Automatic delivery is paused for the moment.",
    )
    [row] = boss.get("/work?kind=delivery")
    assert (row["state"], row["stuck"]) == ("running", False)
    assert boss.get(f"/work/delivery/{delivery.id}")["asked_by"] is None

    delivery.next_at = delivery.created_at = now() - timedelta(hours=3)
    db_session.commit()
    assert runner_side.start_next(db_session)
    assert delivery.status == "FAILED"
    delivery.status, delivery.next_at = "READY", now()
    db_session.commit()
    boss.post(f"/customers/{world.team.id}/pause", 200)
    assert runner_side.start_next(db_session)
    assert (delivery.status, delivery.reason) == (
        "BLOCKED",
        "CloudPilot paused new work of this team.",
    )


# ───────────────────────── numbers ─────────────────────────
def test_overview_and_the_use_of_language_models(
    hire: Hire, world: World, db_session: Session
) -> None:
    world.release()

    def call(task: str, outcome: str, usd: float | None, team: Team | None = world.team) -> AiCall:
        return AiCall(
            team_id=team.id if team else None,
            task=task,
            provider="anthropic",
            model="claude",
            outcome=outcome,
            input_tokens=100,
            output_tokens=10 if outcome == "ok" else 0,
            cost_usd=usd,
            latency_ms=1200,
        )

    db_session.add_all(
        [call("design", "ok", 0.25), call("design", "timeout", None), call("ask", "ok", 0.5, None)]
    )
    db_session.commit()
    billing = hire("BILLING")
    numbers = billing.get("/overview")
    assert numbers["live_environments"] == 1
    assert numbers["managed_monthly_usd"] > 0
    assert [step["teams"] for step in numbers["funnel"]] == [1, 1, 1, 1, 1, 1]

    use = billing.get("/ai?days=7")
    assert (use["total"]["calls"], use["total"]["failed"], use["total"]["usd"]) == (3, 1, 0.75)
    assert {row["name"]: row["usd"] for row in use["by_team"]} == {
        world.team.name: 0.25,
        "No team": 0.5,
    }
    assert [(f["outcome"], f["calls"]) for f in use["failures"]] == [("timeout", 1)]
    db_session.add(call("ask", "ok", None, None))  # a model without a price
    db_session.commit()
    assert billing.get("/ai")["total"]["usd"] is None
    assert billing.get(f"/customers/{world.team.id}")["ai_usd_30_days"] == 0.25


# ───────────────────────── staff and their log ─────────────────────────
def test_a_superadmin_manages_staff_but_not_alone_and_not_themselves(
    hire: Hire, db_session: Session
) -> None:
    boss, second = hire(), hire()
    assert boss.post("/staff", 200, login="New-Person", role="SUPPORT")["done"] is True
    boss.post("/staff", 409, login="new-person", role="SUPPORT")
    [person] = [p for p in boss.get("/staff") if p["login"] == "new-person"]
    assert (person["role"], person["added_by"]) == ("SUPPORT", boss.person.github_login)
    assert boss.post(f"/staff/{person['id']}/role", 200, role="ENGINEER")["done"] is True
    asked = boss.post(f"/staff/{person['id']}/role", 200, role="SUPERADMIN")
    second.ask("POST", f"/changes/{asked['change_id']}/decision", 204, agree=True)
    roles = {p["login"]: p["role"] for p in boss.get("/staff")}
    assert roles["new-person"] == "SUPERADMIN"
    boss.post(f"/staff/{boss.person.id}/role", 400, role="SUPPORT")
    boss.post(f"/staff/{person['id']}/remove")
    boss.post(f"/staff/{person['id']}/remove", 404)
    asked = boss.post("/staff", 200, login="new-person", role="SUPERADMIN")
    assert asked["done"] is False


def test_the_log_shows_when_somebody_changed_it(
    hire: Hire, world: World, db_session: Session
) -> None:
    boss = hire()
    boss.post(f"/customers/{world.team.id}/pause", 200)
    log = boss.get(f"/log?team_id={world.team.id}")
    assert [(e["staff"], e["action"], e["team_name"], e["reason"]) for e in log["entries"]] == [
        (boss.person.github_login, "TEAM_PAUSED", world.team.name, "Ticket 4711")
    ]
    assert boss.get("/log/check") == {"intact": True, "first_changed": None}
    assert boss.get("/log")["next"] is None

    with pytest.raises(DBAPIError, match="append-only"), db_session.begin_nested():
        db_session.execute(text("DELETE FROM staff_audit_logs"))
    db_session.execute(text("ALTER TABLE staff_audit_logs DISABLE TRIGGER USER"))
    db_session.execute(
        text("UPDATE staff_audit_logs SET reason = 'nothing' WHERE action = 'TEAM_PAUSED'")
    )
    entry = db_session.scalars(
        select(StaffAuditLog).where(StaffAuditLog.action == "TEAM_PAUSED")
    ).one()
    db_session.expire_all()
    assert first_changed(db_session) == entry.id
    assert boss.get("/log/check")["intact"] is False


def test_the_first_ones_are_added_on_the_server(
    db_session: Session, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from contextlib import nullcontext

    monkeypatch.setattr(staff, "SessionLocal", lambda: nullcontext(db_session))
    assert staff.main(["add", "Mona", "GOD"]) == 2
    assert staff.main(["add", "Mona", "SUPERADMIN"]) == 0
    assert "mona can sign in" in capsys.readouterr().out
    person = db_session.scalars(select(StaffUser).where(StaffUser.github_login == "mona")).one()
    assert (person.role, person.added_by) == ("SUPERADMIN", None)


def test_the_grants_are_printed_for_the_administrator(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert grants.main([]) == 2
    assert grants.main([ROLE]) == 0
    printed = capsys.readouterr().out
    assert printed.rstrip().endswith("COMMIT;")
    assert f"GRANT UPDATE (cancel_requested, replan_at) ON deployments TO {ROLE};" in printed
