import uuid
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import ACCESS_COOKIE
from app.models import Plan, Repository, Subscription, Team, TeamMember, User
from tests.factories import headers_for, make_project, make_team, make_user, session_key

FRONTEND = "http://localhost:3000"


@pytest.fixture
def owner_user(db_session: Session) -> User:
    user = User(github_user_id="2001", name="Alice Boss", email="alice.boss@example.com")
    db_session.add(user)
    db_session.flush()
    return user


@pytest.fixture
def member_user(db_session: Session) -> User:
    user = User(github_user_id="2002", name="Bob Worker", email="bob.worker@example.com")
    db_session.add(user)
    db_session.flush()
    return user


@pytest.fixture
def setup_team(db_session: Session, owner_user: User, member_user: User) -> Team:
    team = Team(name="Engineering Team")
    db_session.add(team)
    db_session.flush()

    m1 = TeamMember(team_id=team.id, user_id=owner_user.id, role="OWNER")
    m2 = TeamMember(team_id=team.id, user_id=member_user.id, role="DEVELOPER")
    db_session.add_all([m1, m2])

    free_plan = Plan(
        code=f"FREE_{uuid.uuid4().hex[:6]}",
        name="Free",
        monthly_price=Decimal("0.00"),
        limits={"max_projects": 2},
    )
    db_session.add(free_plan)
    db_session.flush()

    from datetime import UTC, datetime

    now = datetime.now(UTC)
    sub = Subscription(
        team_id=team.id,
        plan_id=free_plan.id,
        status="ACTIVE",
        price_at_subscription=Decimal("0.00"),
        started_at=now,
        current_period_start=now,
    )
    db_session.add(sub)
    db_session.commit()
    return team


def auth_client(client: TestClient, user: User) -> TestClient:
    client.cookies.set(ACCESS_COOKIE, session_key(user))
    return client


def test_list_and_create_teams(
    client: TestClient, db_session: Session, owner_user: User, setup_team: Team
) -> None:
    auth_client(client, owner_user)

    # List teams
    res = client.get("/teams")
    assert res.status_code == 200
    teams = res.json()
    assert len(teams) >= 1
    assert any(t["id"] == str(setup_team.id) for t in teams)

    # Create team
    create_res = client.post(
        "/teams",
        json={"name": "New Ventures"},
        headers={"Origin": FRONTEND},
    )
    assert create_res.status_code == 201
    created = create_res.json()
    assert created["name"] == "New Ventures"
    assert created["role"] == "OWNER"


def test_project_crud_and_permissions(
    client: TestClient,
    db_session: Session,
    owner_user: User,
    member_user: User,
    setup_team: Team,
) -> None:
    # 1. Member cannot create project (requires ADMIN+)
    auth_client(client, member_user)
    denied = client.post(
        f"/teams/{setup_team.id}/projects",
        json={"name": "Member Project"},
        headers={"Origin": FRONTEND},
    )
    assert denied.status_code == 403

    # 2. Owner creates project
    auth_client(client, owner_user)
    res = client.post(
        f"/teams/{setup_team.id}/projects",
        json={"name": "Payment Gateway", "description": "Handles payments"},
        headers={"Origin": FRONTEND},
    )
    assert res.status_code == 201
    project = res.json()
    project_id = project["id"]
    assert project["name"] == "Payment Gateway"
    assert project["status"] == "ACTIVE"

    # 3. List projects
    list_res = client.get(f"/teams/{setup_team.id}/projects")
    assert list_res.status_code == 200
    assert any(p["id"] == project_id for p in list_res.json())

    # 4. Get project details
    get_res = client.get(f"/projects/{project_id}")
    assert get_res.status_code == 200
    assert get_res.json()["name"] == "Payment Gateway"

    # 5. Update project
    patch_res = client.patch(
        f"/projects/{project_id}",
        json={"name": "Payment Service v2"},
        headers={"Origin": FRONTEND},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["name"] == "Payment Service v2"

    # 6. Archive project
    archive_res = client.post(
        f"/projects/{project_id}/archive",
        headers={"Origin": FRONTEND},
    )
    assert archive_res.status_code == 200
    assert archive_res.json()["status"] == "ARCHIVED"


def test_project_quota_exceeded(
    client: TestClient,
    db_session: Session,
    owner_user: User,
    setup_team: Team,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "billing_enabled", True)
    auth_client(client, owner_user)

    # Create project 1 (limit is 2)
    p1 = client.post(
        f"/teams/{setup_team.id}/projects",
        json={"name": "App One"},
        headers={"Origin": FRONTEND},
    )
    assert p1.status_code == 201

    # Create project 2
    p2 = client.post(
        f"/teams/{setup_team.id}/projects",
        json={"name": "App Two"},
        headers={"Origin": FRONTEND},
    )
    assert p2.status_code == 201

    # Create project 3 (should exceed quota)
    p3 = client.post(
        f"/teams/{setup_team.id}/projects",
        json={"name": "App Three"},
        headers={"Origin": FRONTEND},
    )
    assert p3.status_code == 403
    assert p3.json()["error"]["code"] == "PLAN_LIMIT_REACHED"

    # while nobody can choose a larger plan, the limit would be a dead end
    monkeypatch.setattr(settings, "billing_enabled", False)
    more = client.post(
        f"/teams/{setup_team.id}/projects",
        json={"name": "App Three"},
        headers={"Origin": FRONTEND},
    )
    assert more.status_code == 201


def test_team_details_update_and_members(
    client: TestClient, db_session: Session, owner_user: User, setup_team: Team
) -> None:
    auth_client(client, owner_user)

    team_res = client.get(f"/teams/{setup_team.id}")
    assert team_res.status_code == 200
    assert team_res.json()["name"] == "Engineering Team"
    assert team_res.json()["member_count"] >= 1

    team_update = client.patch(
        f"/teams/{setup_team.id}",
        json={"name": "Engineering Alpha"},
        headers={"Origin": FRONTEND},
    )
    assert team_update.status_code == 200
    assert team_update.json()["name"] == "Engineering Alpha"

    members_res = client.get(f"/teams/{setup_team.id}/members")
    assert members_res.status_code == 200
    members = members_res.json()
    assert len(members) >= 2
    assert any(m["role"] == "OWNER" for m in members)


def test_project_list_uses_a_fixed_number_of_queries(
    client: TestClient, db_session: Session
) -> None:
    """The list must not issue extra queries per project (N+1)."""
    user = make_user(db_session)
    team = make_team(db_session, {user: "OWNER"}, max_projects=100)

    def queries_for_list() -> int:
        statements: list[str] = []

        def record(_conn, _cursor, statement, *_args) -> None:
            statements.append(statement)

        bind = db_session.get_bind()
        event.listen(bind, "before_cursor_execute", record)
        try:
            response = client.get("/projects", headers=headers_for(user))
        finally:
            event.remove(bind, "before_cursor_execute", record)
        assert response.status_code == 200
        return len(statements)

    make_project(db_session, team)
    with_one = queries_for_list()
    for _ in range(12):
        make_project(db_session, team)
    assert queries_for_list() == with_one


def test_project_list_counts_repositories_and_deployments(
    client: TestClient, db_session: Session
) -> None:
    user = make_user(db_session)
    team = make_team(db_session, {user: "OWNER"})
    busy, empty = make_project(db_session, team, "Busy"), make_project(db_session, team, "Empty")
    for n in range(2):
        db_session.add(
            Repository(
                project_id=busy.id,
                host_repository_id=f"77{n}",
                owner="acme",
                name=f"app-{n}",
                url=f"https://github.com/acme/app-{n}",
                default_branch="main",
            )
        )
    db_session.flush()

    listed = {p["id"]: p for p in client.get("/projects", headers=headers_for(user)).json()}
    assert listed[str(busy.id)]["repository_count"] == 2
    assert listed[str(empty.id)]["repository_count"] == 0
    assert listed[str(busy.id)]["team_name"] == team.name
    assert listed[str(empty.id)]["deployment_count"] == 0
