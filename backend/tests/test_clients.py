"""A team that works for several clients (ADR-088): what belongs to one does not mix with another,
and somebody who was invited to one learns nothing of the rest."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.alerts import tell
from app.db.tenancy import act_for, act_for_nobody
from app.main import app
from app.models import (
    Alert,
    ArchitectureVersion,
    AuditLog,
    Client,
    Deployment,
    Environment,
    Notification,
    NotificationChannel,
    Project,
    Server,
    SiteCheck,
    TeamMember,
    UsageDay,
    User,
)
from app.modules.billing import clock
from tests.deploy_world import World, build_world
from tests.factories import (
    headers_for,
    make_account,
    make_environment,
    make_project,
    make_team,
    make_user,
)
from tests.fakes import FakeGitHub


@pytest.fixture
def world(
    client: Any, db_session: Session, fake_github: FakeGitHub, monkeypatch: pytest.MonkeyPatch
) -> World:
    return build_world(client, db_session, fake_github, monkeypatch)


def add(world: World, name: str) -> str:
    return str(world.post(f"/teams/{world.team.id}/clients", {"name": name}, 201)["id"])


def patch(world: World, path: str, body: dict[str, Any], status: int = 200) -> Any:
    response = world.client.patch(path, json=body, headers=world.h)
    assert response.status_code == status, response.text
    return response.json()


def give(world: World, client_id: str) -> None:
    patch(world, f"/projects/{world.project.id}", {"client_id": client_id})


def person_of(world: World, client_id: str, role: str = "VIEWER") -> User:
    """Through the invitation, as in life."""
    user = make_user(world.db, "Guest")
    body = {"email": user.email, "role": role, "client_id": client_id}
    link = world.post(f"/teams/{world.team.id}/invitations", body, 201)["link"]
    h, key = headers_for(user), {"key": link.split("#")[1]}
    shown = world.client.post("/invitations/preview", json=key, headers=h).json()
    assert "client" in shown, shown
    assert shown["client"] == world.db.get_one(Client, uuid.UUID(client_id)).name
    assert world.client.post("/invitations/accept", json=key, headers=h).status_code == 200
    return user


def as_(world: World, user: User, path: str, status: int = 200) -> Any:
    response = world.client.get(path, headers=headers_for(user))
    assert response.status_code == status, response.text
    return response.json()


# ───────────────────────── clients ─────────────────────────
def test_a_team_keeps_its_clients(world: World) -> None:
    books = add(world, "  Nile   Books ")
    listed = world.get(f"/teams/{world.team.id}/clients")
    assert [(c["name"], c["projects"], c["people"]) for c in listed] == [("Nile Books", [], 0)]
    again = world.post(f"/teams/{world.team.id}/clients", {"name": "nile books"}, 409)
    assert "already" in again["error"]["message"]
    renamed = patch(world, f"/clients/{books}", {"name": "Delta Books", "report_language": "ar"})
    assert (renamed["name"], renamed["report_language"]) == ("Delta Books", "ar")

    give(world, books)
    [read] = world.get(f"/teams/{world.team.id}/clients")
    assert [p["name"] for p in read["projects"]] == [world.project.name]
    refused = world.client.delete(f"/clients/{books}", headers=world.h)
    assert refused.status_code == 409
    assert refused.json()["error"]["details"]["projects"] == 1
    patch(world, f"/projects/{world.project.id}", {"client_id": None})
    assert world.client.delete(f"/clients/{books}", headers=world.h).status_code == 204
    assert world.get(f"/teams/{world.team.id}/clients") == []
    patch(world, f"/clients/{books}", {"name": "Back"}, 404)
    add(world, "Delta Books")  # the name is free again
    done = world.db.scalars(
        select(AuditLog.action)
        .where(AuditLog.action.startswith("CLIENT_"))
        .order_by(AuditLog.created_at, AuditLog.id)
    ).all()
    assert done == [
        "CLIENT_ADDED",
        "CLIENT_UPDATED",
        "CLIENT_ASSIGNED",
        "CLIENT_ASSIGNED",
        "CLIENT_ARCHIVED",
        "CLIENT_ADDED",
    ]


def test_only_who_manages_projects_decides_about_clients(world: World) -> None:
    books = add(world, "Nile Books")
    developer = make_user(world.db, "Dev")
    world.db.add(TeamMember(team_id=world.team.id, user_id=developer.id, role="DEVELOPER"))
    world.db.commit()
    h = headers_for(developer)
    assert as_(world, developer, f"/teams/{world.team.id}/clients")[0]["name"] == "Nile Books"
    path = f"/teams/{world.team.id}/clients"
    assert world.client.post(path, json={"name": "Mine"}, headers=h).status_code == 403
    renamed = world.client.patch(f"/clients/{books}", json={"name": "Mine"}, headers=h)
    assert renamed.status_code == 403
    stranger = make_user(world.db, "Stranger")
    make_team(world.db, {stranger: "OWNER"})
    for path in (f"/clients/{books}", f"/clients/{books}/report"):
        as_(world, stranger, path, 404)


def test_a_client_belongs_to_its_team(world: World) -> None:
    other = make_team(world.db, {world.owner: "OWNER"}, name="Another")
    books = add(world, "Nile Books")
    body = {"name": "Shop", "client_id": books}
    world.post(f"/teams/{other.id}/projects", body, 404)
    assert world.post(f"/teams/{world.team.id}/projects", body, 201)["client_name"] == "Nile Books"
    # the database says so too
    foreign = make_project(world.db, other)
    world.db.commit()
    foreign.client_id = uuid.UUID(books)
    with pytest.raises(IntegrityError):
        world.db.flush()
    world.db.rollback()


# ───────────────────────── places ─────────────────────────
def test_nothing_of_one_client_lands_at_another(world: World) -> None:
    books, travel = add(world, "Nile Books"), add(world, "Sinai Travel")
    give(world, books)
    account = f"/aws-accounts/{world.account.id}"
    refused = patch(world, account, {"client_id": travel}, 409)["error"]
    assert refused["details"]["projects"] == [world.project.name]
    assert patch(world, account, {"client_id": books})["client_id"] == books
    # now the project cannot leave without its environment
    leaving = patch(world, f"/projects/{world.project.id}", {"client_id": travel}, 409)
    assert "belongs to another client" in leaving["error"]["message"]

    theirs = make_account(world.db, world.team)
    world.db.commit()
    patch(world, f"/aws-accounts/{theirs.id}", {"client_id": travel})
    body = {"name": "second", "size": "staging", "aws_account_id": str(theirs.id)}
    path = f"/projects/{world.project.id}/environments"
    assert "another client" in world.post(path, body, 409)["error"]["message"]
    patch(world, f"/aws-accounts/{theirs.id}", {"client_id": None})
    body["name"] = "third"
    world.post(path, body, 201)  # an account of nobody in particular takes everybody


# ───────────────────────── somebody of one client ─────────────────────────
def test_somebody_of_one_client_sees_its_projects_and_works_there(world: World) -> None:
    books, travel = add(world, "Nile Books"), add(world, "Sinai Travel")
    give(world, books)
    other = make_project(world.db, world.team, "Secret of Sinai")
    other.client_id = uuid.UUID(travel)
    world.db.commit()
    released = world.release()
    guest = person_of(world, books, "APPROVER")

    [team] = [t for t in as_(world, guest, "/teams") if t["id"] == str(world.team.id)]
    assert (team["client"]["name"], team["permissions"]) == ("Nile Books", ["view"])
    assert (team["member_count"], team["project_count"]) == (1, 1)
    assert [p["name"] for p in as_(world, guest, "/projects")] == [world.project.name]
    listed = as_(world, guest, f"/teams/{world.team.id}/projects")
    assert [p["name"] for p in listed] == [world.project.name]
    project = as_(world, guest, f"/projects/{world.project.id}")
    assert project["permissions"] == ["approve", "details", "view"]
    assert as_(world, guest, f"/deployments/{released['id']}")["status"] == "SUCCESS"
    overview = as_(world, guest, "/overview")
    assert [e["project_name"] for e in overview["environments"]] == [world.project.name]
    assert as_(world, guest, f"/clients/{books}/report")["client"] == "Nile Books"
    as_(world, guest, f"/clients/{travel}/report", 404)
    as_(world, guest, f"/projects/{other.id}", 404)
    [member] = as_(world, guest, f"/teams/{world.team.id}/members")
    assert member["user_id"] == str(guest.id)

    # an approval of theirs counts
    second = world.deploy()
    if second["status"] == "SOURCE_QUEUED":
        world.run("source")
    world.run("plan")
    plan = world.get(f"/deployments/{second['id']}")
    answer = world.client.post(
        f"/deployments/{second['id']}/approve",
        json={"decision": "APPROVED", "plan_hash": plan["plan_hash"]},
        headers=headers_for(guest),
    )
    assert answer.status_code == 200, answer.text


def test_no_route_tells_them_about_the_rest(world: World) -> None:
    """Every route there is, with the ids of another client's things. A new one is covered without
    a change here."""
    books, travel = add(world, "Nile Books"), add(world, "Sinai Travel")
    give(world, books)
    patch(world, f"/aws-accounts/{world.account.id}", {"client_id": books})
    mine = make_project(world.db, world.team, "Sinai site")
    mine.client_id = uuid.UUID(travel)
    server = Server(id=uuid.uuid4(), team_id=world.team.id, name="books-server")
    world.db.add(server)
    world.db.commit()
    released = world.release()
    member = world.owner
    design = world.db.get_one(ArchitectureVersion, uuid.UUID(world.version_id))
    guest = person_of(world, travel, "DEVELOPER")
    known = {
        "team_id": world.team.id,
        "project_id": world.project.id,
        "environment_id": world.environment.id,
        "deployment_id": released["id"],
        "repo_id": released["repository_id"],
        "repository_id": released["repository_id"],
        "analysis_id": released["analysis_id"],
        "architecture_id": design.architecture_id,
        "version_number": design.version_number,
        "client_id": books,
        "account_id": world.account.id,
        "server_id": server.id,
        "user_id": member.id,
    }
    secrets = [
        *("Nile Books", "books-server", world.project.name, str(world.project.id)),
        *(str(world.environment.id), world.account.aws_account_id, str(member.email)),
    ]
    h, answered = headers_for(guest), set()
    for route, operations in app.openapi()["paths"].items():
        if route.startswith(("/agent/", "/auth/")):  # programs, and one's own session
            continue
        path = re.sub(r"\{(\w+)\}", lambda m: str(known.get(m[1], uuid.uuid4())), route)
        for method in operations:
            answer = world.client.request(
                method, path, headers=h, json=None if method == "get" else {}
            )
            assert answer.status_code < 500 or answer.status_code == 503, f"{method} {route}"
            for secret in secrets:
                assert secret not in answer.text, f"{method} {route} tells {secret}"
            if answer.status_code < 300 and known.keys() & set(re.findall(r"\{(\w+)\}", route)):
                answered.add(f"{method} {route}")
    assert world.client.get("/auth/me", headers=h).status_code == 200  # signed in all the way
    # what they reach is about themselves and the name of the team
    assert answered == {
        "get /teams/{team_id}",
        "get /teams/{team_id}/apps",
        "get /teams/{team_id}/channels",
        "get /teams/{team_id}/gitlab",
        "get /teams/{team_id}/members",
        "get /teams/{team_id}/projects",
        "get /teams/{team_id}/tokens",
    }


def test_the_database_keeps_clients_apart_too(world: World) -> None:
    """For the day a query forgets to ask."""
    books, travel = add(world, "Nile Books"), add(world, "Sinai Travel")
    give(world, books)
    guest = person_of(world, travel)
    act_for(world.db, guest)
    assert world.db.scalars(select(Project)).all() == []
    assert world.db.scalars(select(Environment)).all() == []
    assert [c.name for c in world.db.scalars(select(Client))] == ["Sinai Travel"]
    act_for(world.db, world.owner)
    assert len(world.db.scalars(select(Client)).all()) == 2
    act_for_nobody(world.db)


def test_roles_about_the_whole_team_are_not_for_them(world: World) -> None:
    books = add(world, "Nile Books")
    path = f"/teams/{world.team.id}/invitations"
    body = {"email": "a@example.com", "role": "ADMIN", "client_id": books}
    assert world.client.post(path, json=body, headers=world.h).status_code == 422
    guest = person_of(world, books)
    member = f"/teams/{world.team.id}/members/{guest.id}"
    assert "one client" in patch(world, member, {"role": "ADMIN"}, 400)["error"]["message"]
    assert patch(world, member, {"role": "APPROVER"})["client_id"] == books
    exception = {"user_id": str(guest.id), "project_id": str(world.project.id), "role": "DEVELOPER"}
    refused = world.post(f"/teams/{world.team.id}/exceptions", exception, 400)
    assert "belongs to one client" in refused["error"]["message"]


def test_their_mail_is_about_their_client(world: World) -> None:
    books, travel = add(world, "Nile Books"), add(world, "Sinai Travel")
    give(world, books)
    for client_id in (books, travel):
        guest = person_of(world, client_id)
        world.db.add(
            NotificationChannel(
                team_id=world.team.id,
                kind="EMAIL",
                name=client_id,
                user_id=guest.id,
                topics=["alerts"],
                created_by=guest.id,
            )
        )
    world.db.commit()
    tell.alert(world.db, world.environment, "ALERT_OPENED", "It does not answer.")
    world.db.flush()
    told = world.db.scalars(
        select(NotificationChannel.name).join(
            Notification, Notification.channel_id == NotificationChannel.id
        )
    ).all()
    assert told == [books]


# ───────────────────────── the report ─────────────────────────
@pytest.fixture
def middle_of_december(monkeypatch: pytest.MonkeyPatch) -> datetime:
    now = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
    monkeypatch.setattr(clock, "now", lambda: now)
    return now


def test_a_month_in_numbers(world: World, middle_of_december: datetime) -> None:
    now = middle_of_december
    books = add(world, "Nile Books")
    give(world, books)
    released = world.release()
    place = world.environment.id
    live = world.db.get_one(Deployment, uuid.UUID(released["id"]))
    live.completed_at = datetime(2026, 11, 20, tzinfo=UTC)
    world.environment.created_at = datetime(2026, 11, 1, tzinfo=UTC)
    world.db.add(SiteCheck(environment_id=place, checked_at=now, streak=4))
    for kind, begun, ended in (
        ("SITE_DOWN", now - timedelta(days=3), now - timedelta(days=3) + timedelta(minutes=31)),
        ("SITE_DOWN", datetime(2026, 11, 30, 23, 0, tzinfo=UTC), datetime(2026, 12, 1, tzinfo=UTC)),
        ("CPU_HIGH", now - timedelta(days=2), now - timedelta(days=1)),
    ):
        world.db.add(
            Alert(
                environment_id=place,
                kind=kind,
                subject="site",
                status="CLOSED",
                message="x",
                opened_at=begun,
                closed_at=ended,
            )
        )
    for day in range(1, 17):
        world.db.add(
            UsageDay(
                team_id=world.team.id,
                day=date(2026, 12, day),
                kind="ENVIRONMENT",
                project_id=world.project.id,
                environment_id=place,
                label="x",
                quantity=Decimal("2.50"),
                basis="aws" if day < 10 else "plan",
            )
        )
    world.db.commit()

    report = world.get(f"/clients/{books}/report")
    assert (report["first"], report["last"]) == ("2026-12-01", "2026-12-16")
    assert report["aws_usd"] == 40.0
    [environment] = report["projects"][0]["environments"]
    assert environment["health"]["state"] == "healthy"
    assert environment["place"]["name"] == world.account.aws_account_id
    # the one from November ended as December began: it counts there
    assert (environment["outages"], environment["minutes_down"]) == (1, 31)
    assert environment["answered_percent"] == 99.86
    assert environment["aws_counted"] is False
    assert environment["releases"] == []

    november = world.get(f"/clients/{books}/report?month=2026-11-05")
    [before] = november["projects"][0]["environments"]
    [release] = before["releases"]
    assert release["approved_by"]["name"] == world.owner.name
    assert release["commit_sha"] == released["commit_sha"]
    assert (before["health"], before["minutes_down"]) == (None, 60)
    assert november["last"] == "2026-11-30"
    path = f"/clients/{books}/report?month=2027-01-01"
    assert world.client.get(path, headers=world.h).status_code == 400


def test_costs_month_by_month(world: World, middle_of_december: datetime) -> None:
    del middle_of_december
    books = add(world, "Nile Books")
    for day, kind, usd in (
        (date(2026, 11, 3), "ENVIRONMENT", "10"),
        (date(2026, 11, 4), "COPY", "2.5"),
        (date(2026, 12, 2), "ENVIRONMENT", "4"),
        (date(2026, 5, 2), "ENVIRONMENT", "99"),  # too long ago
    ):
        world.db.add(
            UsageDay(
                team_id=world.team.id,
                day=day,
                kind=kind,
                project_id=world.project.id,
                environment_id=world.environment.id,
                label="x",
                quantity=Decimal(usd),
                basis="plan",
            )
        )
    world.db.commit()
    months = world.get(f"/teams/{world.team.id}/costs?months=3")
    assert [month["first"] for month in months] == ["2026-10-01", "2026-11-01", "2026-12-01"]
    assert [[p["usd"] for p in month["projects"]] for month in months] == [[], [12.5], [4.0]]
    assert (months[1]["projects"][0]["project"], months[1]["projects"][0]["client"]) == (
        world.project.name,
        None,
    )
    # nothing belongs to the client yet, and then the project does
    assert all(not month["projects"] for month in world.get(f"/clients/{books}/costs"))
    give(world, books)
    assert world.get(f"/clients/{books}/costs")[-1]["projects"][0]["client"] == "Nile Books"
    # somebody who sees one client does not see what the team pays
    guest = person_of(world, books)
    as_(world, guest, f"/teams/{world.team.id}/costs", 403)


def test_a_restricted_environment_stays_closed_in_the_report(world: World) -> None:
    books = add(world, "Nile Books")
    give(world, books)
    world.release()
    world.environment.restricted = True
    world.db.commit()
    guest = person_of(world, books)
    [environment] = as_(world, guest, f"/clients/{books}/report")["projects"][0]["environments"]
    assert environment["hidden"] is True
    assert environment["url"] is None
    assert as_(world, guest, f"/projects/{world.project.id}/handover")["environments"] == []


# ───────────────────────── handing over ─────────────────────────
def test_a_project_can_be_handed_over(world: World) -> None:
    books = add(world, "Nile Books")
    give(world, books)
    make_environment(world.db, world.project, world.account, name="later")
    world.db.commit()
    released = world.release()
    read = world.get(f"/projects/{world.project.id}/handover")
    assert (read["client"], read["project"]) == ("Nile Books", world.project.name)
    assert read["repositories"][0]["url"].startswith("https://github.com/")
    running, waiting = sorted(read["environments"], key=lambda e: e["commit_sha"] is None)
    assert running["commit_sha"] == released["commit_sha"]
    assert any(world.account.aws_account_id in line for line in running["kept"])
    assert (waiting["url"], waiting["kept"]) == (None, [])
    assert "value" not in str(running["variables"])
