"""CloudPilot's staff look at a customer's pages: with consent, for a while, and never more."""

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.alerts import send
from app.core.config import settings
from app.core.security import ACCESS_COOKIE
from app.main import app
from app.models import AuditLog, Environment, SupportConsent, SupportVisit
from app.modules.support import service as support
from tests.deploy_world import World, build_world
from tests.factories import headers_for, make_environment, make_team, make_user
from tests.fakes import FakeGitHub
from tests.ops_world import Console, Hire


@pytest.fixture
def world(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> World:
    return build_world(client, db_session, fake_github, monkeypatch)


def allow(world: World, hours: int = 1) -> Any:
    answer = world.client.put(
        f"/teams/{world.team.id}/support", json={"hours": hours}, headers=world.h
    )
    assert answer.status_code == 200, answer.text
    return answer.json()


def visit(world: World, hire: Hire, staff: Console | None = None) -> TestClient:
    """A browser of somebody of the staff, inside."""
    started = (staff or hire("SUPPORT", "salma")).post(f"/customers/{world.team.id}/visit", 200)
    key = urlsplit(started["url"]).fragment
    browser = TestClient(app, headers={"Origin": settings.frontend_url})
    entered = browser.post("/support/enter", json={"key": key})
    assert entered.status_code == 200, entered.text
    assert entered.json() == {"team_id": str(world.team.id)}
    assert browser.post("/support/enter", json={"key": key}).status_code == 404  # once
    world.db.expire_all()
    return browser


def test_nobody_looks_without_consent(world: World, hire: Hire) -> None:
    staff = hire("SUPPORT")
    path = f"/customers/{world.team.id}/visit"
    refused = staff.post(path, 409)
    assert "No owner of this team allows" in refused["error"]["message"]
    until = allow(world)["until"]
    assert staff.get(f"/customers/{world.team.id}")["support_until"] is not None
    assert datetime.fromisoformat(until) > datetime.now(UTC) + timedelta(minutes=59)
    hire("BILLING").post(path, 403)
    # only owners allow it
    admin = make_user(world.db, "Admin")
    make_team(world.db, {admin: "OWNER"})
    foreign = world.client.put(
        f"/teams/{world.team.id}/support", json={"hours": 1}, headers=headers_for(admin)
    )
    assert foreign.status_code == 404


def test_support_sees_the_pages_and_not_the_person(world: World, hire: Hire) -> None:
    released = world.release()
    other = make_team(world.db, {world.owner: "OWNER"}, name="Another of the same owner")
    secret_place = make_environment(world.db, world.project, world.account, name="vault")
    secret_place.restricted = True
    world.db.commit()
    allow(world)
    browser = visit(world, hire)

    me = browser.get("/auth/me").json()
    assert (me["name"], me["email"]) == ("CloudPilot support (salma)", None)
    assert me["support"]["team_id"] == str(world.team.id)
    assert [team["id"] for team in browser.get("/teams").json()] == [str(world.team.id)]
    assert browser.get("/teams").json()[0]["permissions"] == ["details", "team", "view"]
    assert browser.get(f"/teams/{other.id}").status_code == 404
    read = browser.get(f"/deployments/{released['id']}").json()
    assert read["status"] == "SUCCESS"
    environment = browser.get(f"/environments/{world.environment.id}").json()
    assert environment["permissions"] == ["details", "team", "view"]
    vault = browser.get(f"/environments/{secret_place.id}").json()
    assert vault["permissions"] == ["view"]
    for path in ("audit", "billing", "invitations", "support"):
        assert browser.get(f"/teams/{world.team.id}/{path}").status_code == 403, path
    assert browser.get(f"/assistant/questions/{uuid.uuid4()}").status_code == 403


def test_support_changes_nothing_whatever_the_route(world: World, hire: Hire) -> None:
    """Every route that writes and asks for a person. A new one is covered without a change here."""
    allow(world)
    browser = visit(world, hire)
    known = {"team_id": world.team.id, "project_id": world.project.id}
    known["environment_id"] = world.environment.id
    walked = 0
    for route, operations in app.openapi()["paths"].items():
        path = re.sub(r"\{(\w+)\}", lambda m: str(known.get(m[1], uuid.uuid4())), route)
        if route in WITHOUT_A_PERSON or route.startswith("/agent/"):
            continue
        for method in operations.keys() - {"get", "head"}:
            answer = browser.request(method, path, json={})
            assert answer.status_code == 403, f"{method} {route}: {answer.status_code}"
            assert "can look at this and not change it" in answer.text, route
            walked += 1
    assert walked > 70


# routes that ask for a key or signature of their own instead of a person
WITHOUT_A_PERSON = {
    "/auth/dev-login",
    "/auth/email-login",
    "/auth/logout",
    "/invitations/preview",
    "/oauth/register",
    "/webhooks/gitlab",
    "/oauth/token",
    "/pipelines/sign-in",
    "/support/enter",
    "/support/leave",
    "/webhooks/aws-alarms",
    "/webhooks/github",
    "/webhooks/payments/{name}",
}


def test_a_visit_ends(world: World, hire: Hire) -> None:
    allow(world)
    staff = hire("SUPPORT", "salma")
    browser = visit(world, hire, staff)
    [row] = world.db.scalars(select(SupportVisit))
    assert row.expires_at < datetime.now(UTC) + timedelta(minutes=31)
    # by itself
    row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    world.db.commit()
    assert browser.get("/teams").status_code == 401
    # when support leaves
    browser = visit(world, hire, staff)
    key = browser.cookies[ACCESS_COOKIE]
    assert browser.post("/support/leave").status_code == 204
    assert browser.get("/teams").status_code == 401
    again = TestClient(app, cookies={ACCESS_COOKIE: key})
    assert again.get("/teams").status_code == 401
    # when the owner has seen enough
    browser = visit(world, hire, staff)
    assert browser.get("/teams").status_code == 200
    ended = world.client.delete(f"/teams/{world.team.id}/support", headers=world.h).json()
    assert ended["until"] is None
    assert [one["staff_login"] for one in ended["visits"]] == ["salma"] * 3
    assert browser.get("/teams").status_code == 401
    assert browser.post("/support/leave").status_code == 204


def test_a_door_closes_after_a_minute(world: World, hire: Hire) -> None:
    allow(world)
    started = hire("SUPPORT").post(f"/customers/{world.team.id}/visit", 200)
    world.db.execute(
        update(SupportVisit).values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )
    world.db.commit()
    key = urlsplit(started["url"]).fragment
    origin = {"Origin": settings.frontend_url}
    late = world.client.post("/support/enter", json={"key": key}, headers=origin)
    assert late.status_code == 404
    # the key of the door is not one of a session
    assert world.client.get("/teams", headers={"Authorization": f"Bearer {key}"}).status_code == 401
    assert support.sign_in(world.db, "cpv_" + "x" * 200) is None


def test_both_logs_and_the_owner_know(
    world: World, hire: Hire, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow(world, 24)
    allow(world, 72)  # longer: the one before ends
    assert len(world.db.scalars(select(SupportConsent)).all()) == 2
    visit(world, hire)
    actions = set(world.db.scalars(select(AuditLog.action)))
    assert {"SUPPORT_ALLOWED", "SUPPORT_LOOKED"} <= actions
    looked = world.db.scalars(select(AuditLog).where(AuditLog.action == "SUPPORT_LOOKED")).one()
    assert looked.details == {"staff": "salma", "reason": "Ticket 4711"}
    mails: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(support, "mail", lambda to, message, why: mails.append((to, message)))
    support.tell(world.db)
    assert mails == []  # this installation sends no mail
    world.db.execute(update(SupportVisit).values(told_at=None))
    world.db.commit()
    monkeypatch.setattr(settings, "smtp_host", "mail.test")
    support.tell(world.db)
    support.tell(world.db)
    [(to, message)] = mails
    assert to == world.owner.email
    assert "salma opened your pages, because: Ticket 4711" in message["text"]

    def fails(*_: Any) -> None:
        raise send.NotSentError("away")

    world.db.execute(update(SupportVisit).values(told_at=None))
    world.db.commit()
    monkeypatch.setattr(support, "mail", fails)
    support.tell(world.db)


def test_an_environment_stays_as_it_is(world: World, hire: Hire) -> None:
    """The same door, tried on what would hurt most."""
    allow(world)
    browser = visit(world, hire)
    before = world.db.get_one(Environment, world.environment.id).settings
    path = f"/environments/{world.environment.id}"
    assert browser.patch(path, json={"settings": {"tasks": 5}}).status_code == 403
    assert browser.delete(path).status_code == 403
    world.db.expire_all()
    assert world.db.get_one(Environment, world.environment.id).settings == before
