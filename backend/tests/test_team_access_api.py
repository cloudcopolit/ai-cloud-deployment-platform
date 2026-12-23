"""Members, invitations, API tokens and the audit log of a team."""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.main import app
from app.models import ApiToken, AuditLog, Project, Team, TeamInvitation, TeamMember, User
from tests.factories import headers_for, make_environment, make_project, make_team, make_user


class Office:
    """A team with an owner, an admin and a developer, and shortcuts to talk to the API."""

    def __init__(self, client: TestClient, db: Session) -> None:
        self.client, self.db = client, db
        self.owner, self.admin = make_user(db, "Olga"), make_user(db, "Adam")
        self.dev, self.stranger = make_user(db, "Dina"), make_user(db, "Sami")
        roles = {self.owner: "OWNER", self.admin: "ADMIN", self.dev: "DEVELOPER"}
        self.team: Team = make_team(db, roles)
        self.project: Project = make_project(db, self.team)
        db.commit()
        self.path = f"/teams/{self.team.id}"

    def ask(
        self, who: User | str, method: str, path: str, body: Any = None, status: int = 200
    ) -> Any:
        headers = {"Authorization": f"Bearer {who}"} if isinstance(who, str) else headers_for(who)
        full = path if path.startswith("/") else f"{self.path}/{path}"
        answer = self.client.request(method, full, json=body, headers=headers)
        assert answer.status_code == status, answer.text
        return answer.json() if answer.content else None

    def role(self, user: User) -> str | None:
        return self.db.scalar(
            select(TeamMember.role).where(
                TeamMember.team_id == self.team.id, TeamMember.user_id == user.id
            )
        )


@pytest.fixture
def office(client: TestClient, db_session: Session) -> Office:
    return Office(client, db_session)


# ───────────────────────── members ─────────────────────────
def test_admins_change_roles_but_not_owners(office: Office) -> None:
    dev = f"members/{office.dev.id}"
    office.ask(office.dev, "PATCH", dev, {"role": "ADMIN"}, 403)
    assert office.ask(office.admin, "PATCH", dev, {"role": "APPROVER"})["role"] == "APPROVER"
    office.ask(office.admin, "PATCH", dev, {"role": "OWNER"}, 403)
    office.ask(office.admin, "PATCH", f"members/{office.owner.id}", {"role": "VIEWER"}, 403)
    office.ask(office.admin, "PATCH", dev, {"role": "BOSS"}, 422)
    office.ask(office.admin, "PATCH", f"members/{office.stranger.id}", {"role": "ADMIN"}, 404)
    office.ask(office.stranger, "GET", "members", status=404)
    entry = office.db.scalar(select(AuditLog).where(AuditLog.action == "MEMBER_ROLE_CHANGED"))
    assert entry is not None
    assert entry.details == {"from": "DEVELOPER", "to": "APPROVER"}


def test_a_team_always_has_an_owner(office: Office) -> None:
    me = f"members/{office.owner.id}"
    office.ask(office.owner, "PATCH", me, {"role": "ADMIN"}, 409)
    office.ask(office.owner, "DELETE", me, status=409)
    office.ask(office.owner, "PATCH", f"members/{office.admin.id}", {"role": "OWNER"})
    office.ask(office.owner, "DELETE", me, status=204)
    assert office.role(office.owner) is None
    office.ask(office.owner, "GET", "members", status=404)


def test_leaving_and_being_removed_end_every_way_in(office: Office) -> None:
    token = office.ask(office.dev, "POST", "tokens", {"name": "laptop"}, 201)["token"]
    body = {"user_id": str(office.dev.id), "project_id": str(office.project.id), "role": "ADMIN"}
    office.ask(office.admin, "POST", "exceptions", body, 201)
    office.ask(token, "GET", "/teams")
    office.ask(office.dev, "DELETE", f"members/{office.admin.id}", status=403)
    office.ask(office.admin, "DELETE", f"members/{office.dev.id}", status=204)
    office.ask(token, "GET", "/teams", status=401)
    assert office.ask(office.admin, "GET", "exceptions") == []
    office.ask(office.admin, "DELETE", f"members/{office.dev.id}", status=404)


def test_exceptions_name_a_place_and_replace_each_other(office: Office) -> None:
    environment = make_environment(office.db, office.project)
    office.db.commit()
    body = {
        "user_id": str(office.dev.id),
        "project_id": str(office.project.id),
        "environment_id": str(environment.id),
        "role": "VIEWER",
    }
    office.ask(office.dev, "POST", "exceptions", body, 403)
    office.ask(office.admin, "POST", "exceptions", body, 201)
    made = office.ask(office.admin, "POST", "exceptions", body | {"role": "APPROVER"}, 201)
    [listed] = office.ask(office.admin, "GET", "exceptions")
    assert (listed["role"], listed["environment_name"]) == ("APPROVER", environment.name)
    for wrong, status in (
        ({"role": "OWNER"}, 422),
        ({"user_id": str(office.owner.id)}, 400),
        ({"user_id": str(office.stranger.id)}, 404),
        ({"project_id": str(environment.id)}, 404),
        ({"environment_id": str(office.project.id)}, 404),
    ):
        office.ask(office.admin, "POST", "exceptions", body | wrong, status)
    office.ask(office.admin, "DELETE", f"exceptions/{made['id']}", status=204)
    office.ask(office.admin, "DELETE", f"exceptions/{made['id']}", status=404)


# ───────────────────────── invitations ─────────────────────────
def key_of(invitation: dict[str, Any]) -> str:
    link: str = invitation["link"]
    return link.partition("#")[2]


def test_an_invitation_is_for_one_person_and_once(office: Office) -> None:
    office.stranger.github_login = "Sami-Dev"
    office.db.commit()
    made = office.ask(
        office.admin, "POST", "invitations", {"github_login": "@sami-dev", "role": "APPROVER"}, 201
    )
    key = {"key": key_of(made)}
    assert made["link"].startswith("http://localhost:3000/invite#cpi_")
    stored = office.db.scalar(select(TeamInvitation))
    assert stored is not None
    assert key["key"] not in json.dumps([stored.token_hash, str(stored.id)])

    seen = office.ask(office.dev, "POST", "/invitations/preview", key)
    assert (seen["person"], seen["is_you"], seen["invited_by"]) == (
        "@sami-dev",
        False,
        office.admin.name,
    )
    refused = office.ask(office.dev, "POST", "/invitations/accept", key, 403)
    assert "is for @sami-dev" in refused["error"]["message"]
    joined = office.ask(office.stranger, "POST", "/invitations/accept", key)
    assert joined["team_id"] == str(office.team.id)
    assert office.role(office.stranger) == "APPROVER"
    office.ask(office.stranger, "POST", "/invitations/accept", key, 404)
    assert office.ask(office.admin, "GET", "invitations") == []


def test_invitations_end(office: Office) -> None:
    email = office.stranger.email or ""
    body = {"email": email.upper()}
    first = office.ask(office.admin, "POST", "invitations", body, 201)
    assert (first["email"], first["role"]) == (email.lower(), "DEVELOPER")
    office.ask(office.admin, "POST", "invitations", body, 409)  # one at a time
    office.ask(office.admin, "DELETE", f"invitations/{first['id']}", status=204)
    office.ask(office.admin, "DELETE", f"invitations/{office.team.id}", status=404)
    office.ask(office.stranger, "POST", "/invitations/accept", {"key": key_of(first)}, 404)

    second = office.ask(office.admin, "POST", "invitations", body, 201)
    office.db.execute(
        update(TeamInvitation).values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
    )
    office.ask(office.stranger, "POST", "/invitations/accept", {"key": key_of(second)}, 404)
    office.ask(office.stranger, "POST", "/invitations/preview", {"key": "cpt_other"}, 404)


def test_who_can_be_invited(office: Office) -> None:
    for body, status in (
        ({}, 422),
        ({"email": "a@b.co", "github_login": "a"}, 422),
        ({"email": "not an address"}, 422),
        ({"github_login": "-x-"}, 422),
        ({"email": office.dev.email}, 409),
        ({"email": "new@example.com", "role": "OWNER"}, 403),
    ):
        office.ask(office.admin, "POST", "invitations", body, status)
    office.ask(office.dev, "POST", "invitations", {"email": "new@example.com"}, 403)


def test_open_invitations_take_a_seat(office: Office) -> None:
    office.db.execute(text("UPDATE plans SET limits = limits || '{\"max_team_members\": 4}'"))
    office.db.commit()
    office.db.expire_all()
    office.ask(office.admin, "POST", "invitations", {"email": "one@example.com"}, 201)
    full = office.ask(office.admin, "POST", "invitations", {"email": "two@example.com"}, 403)
    assert "max 4 member(s)" in full["error"]["message"]


# ───────────────────────── API tokens ─────────────────────────
def test_a_token_is_shown_once_and_limited(office: Office) -> None:
    made = office.ask(office.dev, "POST", "tokens", {"name": "ci", "scopes": ["deploy"]}, 201)
    token = made["token"]
    assert re.fullmatch(r"cpt_[\w-]{43}", token)
    assert (made["scopes"], made["prefix"]) == (["deploy", "read"], token[:10])
    [listed] = office.ask(office.dev, "GET", "tokens")
    assert "token" not in listed
    row = office.db.scalar(select(ApiToken))
    assert row is not None
    assert token not in (row.token_hash, row.name)

    [team] = office.ask(token, "GET", "/teams")
    assert team["permissions"] == ["deploy", "details", "develop", "view"]
    assert row.last_used_at is not None
    refused = office.ask(token, "PATCH", office.path, {"name": "x"}, 403)
    assert refused["error"]["message"].startswith("This token may not")


def test_a_token_has_no_more_rights_than_its_owner(office: Office) -> None:
    scopes = {"name": "all", "scopes": ["read", "deploy", "approve", "variables"]}
    token = office.ask(office.dev, "POST", "tokens", scopes, 201)["token"]
    [team] = office.ask(token, "GET", "/teams")
    assert "approve" not in team["permissions"]
    office.ask(office.admin, "PATCH", f"members/{office.dev.id}", {"role": "VIEWER"})
    [team] = office.ask(token, "GET", "/teams")
    assert team["permissions"] == ["details", "view"]


def test_a_token_stays_in_its_team(office: Office) -> None:
    other = make_team(office.db, {office.dev: "OWNER"})
    theirs = make_project(office.db, other)
    office.db.commit()
    token = office.ask(office.dev, "POST", "tokens", {"name": "ci"}, 201)["token"]
    assert [t["id"] for t in office.ask(token, "GET", "/teams")] == [str(office.team.id)]
    listed = office.ask(token, "GET", "/projects")
    assert [p["id"] for p in listed] == [str(office.project.id)]
    office.ask(token, "GET", f"/projects/{theirs.id}", status=404)


def test_tokens_end(office: Office) -> None:
    first = office.ask(office.dev, "POST", "tokens", {"name": "one"}, 201)
    office.ask(office.stranger, "DELETE", f"tokens/{first['id']}", status=404)
    office.ask(office.admin, "DELETE", f"tokens/{first['id']}", status=204)
    office.ask(first["token"], "GET", "/teams", status=401)
    second = office.ask(office.dev, "POST", "tokens", {"name": "two"}, 201)
    office.db.execute(update(ApiToken).values(expires_at=datetime.now(UTC)))
    office.ask(second["token"], "GET", "/teams", status=401)
    office.ask("cpt_guess", "GET", "/teams", status=401)
    office.client.cookies.set("access_token", second["token"])
    assert office.client.get("/teams").status_code == 401  # never from a cookie
    office.client.cookies.clear()


def test_people_see_their_tokens_and_admins_all(office: Office) -> None:
    office.ask(office.dev, "POST", "tokens", {"name": "mine"}, 201)
    office.ask(office.admin, "POST", "tokens", {"name": "theirs"}, 201)
    assert [t["name"] for t in office.ask(office.dev, "GET", "tokens")] == ["mine"]
    assert {t["user_name"] for t in office.ask(office.owner, "GET", "tokens")} == {
        office.dev.name,
        office.admin.name,
    }
    for number in range(19):
        office.ask(office.dev, "POST", "tokens", {"name": str(number)}, 201)
    office.ask(office.dev, "POST", "tokens", {"name": "one too many"}, 400)


def test_a_reading_token_changes_nothing_anywhere(office: Office) -> None:
    """Every route that can change something, asked with real ids and an empty body."""
    environment = make_environment(office.db, office.project)
    office.db.commit()
    token = office.ask(office.owner, "POST", "tokens", {"name": "reader"}, 201)["token"]
    known = {
        "team_id": office.team.id,
        "project_id": office.project.id,
        "environment_id": environment.id,
        "user_id": office.dev.id,
    }
    asked = 0
    for route, operations in app.openapi()["paths"].items():
        # signing in, calls signed by GitHub or a server, and what is read with a body
        reads = route.endswith(("/estimate", "/logs", "/metrics"))
        if route.startswith(("/auth/", "/webhooks/", "/agent/")) or reads:
            continue
        path = re.sub(r"{(\w+)}", lambda m: str(known.get(m[1], office.team.id)), route)
        for method in operations.keys() - {"get", "head"}:
            answer = office.client.request(
                method, path, json={}, headers={"Authorization": f"Bearer {token}"}
            )
            assert answer.status_code in {400, 403, 404, 422}, (method, route, answer.text)
            asked += 1
    assert asked > 40


# ───────────────────────── audit log ─────────────────────────
def test_the_log_is_read_in_pages_and_by_filter(office: Office) -> None:
    for name in ("a", "b", "c"):
        office.ask(office.dev, "POST", "tokens", {"name": name}, 201)
    office.ask(office.admin, "PATCH", f"members/{office.dev.id}", {"role": "VIEWER"})
    office.ask(office.dev, "GET", "audit", status=403)
    first = office.ask(office.admin, "GET", "audit?limit=3")
    assert [e["action"] for e in first["entries"]] == [
        "MEMBER_ROLE_CHANGED",
        "API_TOKEN_CREATED",
        "API_TOKEN_CREATED",
    ]
    rest = office.client.get(
        f"{office.path}/audit",
        params={"limit": 3, "before": first["next"]},
        headers=headers_for(office.admin),
    ).json()
    assert ([e["details"]["name"] for e in rest["entries"]], rest["next"]) == (["a"], None)
    by_dev = office.ask(office.admin, "GET", f"audit?actor_id={office.dev.id}")["entries"]
    assert {e["actor_name"] for e in by_dev} == {office.dev.name}
    changed = office.ask(office.admin, "GET", "audit?action=MEMBER_ROLE_CHANGED")["entries"]
    assert len(changed) == 1
    about = office.ask(office.admin, "GET", f"audit?target_id={office.dev.id}")["entries"]
    assert [e["id"] for e in about] == [changed[0]["id"]]
    assert office.ask(office.admin, "GET", "audit?until=2020-01-01T00:00:00Z")["entries"] == []
    assert len(office.ask(office.admin, "GET", "audit?since=2020-01-01T00:00:00Z")["entries"]) == 4
    office.ask(office.admin, "GET", "audit?before=nonsense", status=400)
    assert office.ask(office.admin, "GET", "audit/actions")["actions"] == [
        "API_TOKEN_CREATED",
        "MEMBER_ROLE_CHANGED",
    ]


def test_a_change_to_the_log_shows(office: Office) -> None:
    for name in ("a", "b"):
        office.ask(office.dev, "POST", "tokens", {"name": name}, 201)
    good = office.ask(office.admin, "GET", "audit/verification")
    assert (good["intact"], good["entries"]) == (True, 2)
    first = office.db.scalar(select(AuditLog).order_by(AuditLog.created_at).limit(1))
    assert first is not None
    # the database itself refuses this; somebody with full rights could still do it
    office.db.execute(text("ALTER TABLE audit_logs DISABLE TRIGGER USER"))
    office.db.execute(
        update(AuditLog).where(AuditLog.id == first.id).values(details={"name": "changed"})
    )
    office.db.expire_all()
    bad = office.ask(office.admin, "GET", "audit/verification")
    assert (bad["intact"], bad["entries"], bad["broken_entry_id"]) == (False, 0, str(first.id))


def test_the_log_leaves_as_a_file(office: Office) -> None:
    office.ask(office.dev, "POST", "tokens", {"name": '=HYPERLINK("http://x")'}, 201)
    office.dev.name = "=cmd()"
    office.db.commit()
    h = headers_for(office.admin)
    answer = office.client.get(f"{office.path}/audit/export", headers=h)
    assert 'filename="audit-log.csv"' in answer.headers["content-disposition"]
    header, row = list(csv.reader(io.StringIO(answer.text)))
    cells = dict(zip(header, row, strict=True))
    assert cells["actor_name"] == "'=cmd()"  # a spreadsheet does not run it
    lines = office.client.get(f"{office.path}/audit/export?format=jsonl", headers=h).text
    assert json.loads(lines)["action"] == "API_TOKEN_CREATED"
    empty = office.client.get(f"{office.path}/audit/export?action=NOTHING", headers=h).text
    assert empty.startswith("id,created_at,")
