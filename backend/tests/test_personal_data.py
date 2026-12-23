"""What CloudPilot keeps about people, for how long, and how somebody disappears."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.middleware import MAX_BODY_BYTES
from app.jobs import housekeeping
from app.models import (
    ApiToken,
    AuditLog,
    AWSAccount,
    Project,
    RateLimitBucket,
    Team,
    TeamInvitation,
    TeamMember,
    User,
)
from app.modules.auth.service import upsert_external_user
from tests.deploy_world import build_world
from tests.factories import headers_for, make_account, make_project, make_team, make_user
from tests.fakes import FakeGitHub


# ───────────────────────── closing an account ─────────────────────────
def test_a_closed_account_leaves_nothing_that_names_the_person(
    client: TestClient, db_session: Session
) -> None:
    person = upsert_external_user(
        db_session,
        external_id="4711",
        name="Mona Ali",
        email="mona@example.com",
        avatar_url="https://avatars.example/4711",
        github_login="mona",
    )
    own_team = db_session.scalar(select(TeamMember.team_id).where(TeamMember.user_id == person.id))
    owner = make_user(db_session, "Owner")
    shared = make_team(db_session, {owner: "OWNER", person: "DEVELOPER"})
    project = make_project(db_session, db_session.get_one(Team, own_team))
    account = make_account(db_session, db_session.get_one(Team, own_team))
    key = client.post(
        f"/teams/{shared.id}/tokens",
        json={"name": "laptop", "scopes": [], "expires_in_days": 30},
        headers=headers_for(person),
    ).json()["token"]
    h = headers_for(person)

    assert client.delete("/auth/me", headers=h).status_code == 204

    db_session.expire_all()
    row = db_session.get_one(User, person.id)
    assert row.closed_at is not None
    assert [row.name, row.email, row.avatar_url, row.github_login] == [None] * 4
    assert "4711" not in row.github_user_id
    # neither the session nor the token opens anything any more
    assert client.get("/auth/me", headers=h).status_code == 401
    assert client.get("/teams", headers={"Authorization": f"Bearer {key}"}).status_code == 401
    # nobody is left in their own team, so it stands still; the other one goes on
    assert db_session.get_one(Team, own_team).paused_at is not None
    assert db_session.get_one(Project, project.id).status == "ARCHIVED"
    assert db_session.get_one(AWSAccount, account.id).status == "DISCONNECTED"
    assert db_session.get_one(Team, shared.id).paused_at is None
    # the log still says that somebody did it, and its chain is whole
    entry = db_session.scalars(select(AuditLog).where(AuditLog.team_id == shared.id)).all()[-1]
    assert (entry.action, entry.actor_user_id) == ("ACCOUNT_CLOSED", person.id)
    assert audit.verify_chain(db_session, shared.id)

    # the same person may come back, as somebody new
    again = upsert_external_user(
        db_session, external_id="4711", name="Mona Ali", email="mona@example.com"
    )
    assert again.id != person.id


def test_the_only_owner_hands_over_first(client: TestClient, db_session: Session) -> None:
    owner, member = make_user(db_session), make_user(db_session)
    team = make_team(db_session, {owner: "OWNER", member: "ADMIN"}, name="Shop")
    db_session.commit()
    refused = client.delete("/auth/me", headers=headers_for(owner))
    assert refused.status_code == 409
    assert f"somebody else an owner of {team.name}" in refused.json()["error"]["message"]
    assert db_session.get_one(User, owner.id).closed_at is None
    assert client.delete("/auth/me", headers=headers_for(member)).status_code == 204


def test_nobody_leaves_a_running_application_behind(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world = build_world(client, db_session, fake_github, monkeypatch)
    world.deploy()
    refused = client.delete("/auth/me", headers=world.h)
    assert refused.status_code == 409
    assert "Destroy or detach them first" in refused.json()["error"]["message"]


def test_a_token_cannot_close_an_account(client: TestClient, db_session: Session) -> None:
    owner = make_user(db_session)
    team = make_team(db_session, {owner: "OWNER"})
    db_session.commit()
    key = client.post(
        f"/teams/{team.id}/tokens",
        json={"name": "ci", "scopes": [], "expires_in_days": 30},
        headers=headers_for(owner),
    ).json()["token"]
    answer = client.delete("/auth/me", headers={"Authorization": f"Bearer {key}"})
    assert answer.status_code == 403


# ───────────────────────── what is kept ─────────────────────────
def test_the_log_keeps_no_address_of_invited_people(
    client: TestClient, db_session: Session
) -> None:
    owner = make_user(db_session)
    team = make_team(db_session, {owner: "OWNER"})
    db_session.commit()
    body = {"email": "somebody.else@example.com", "role": "VIEWER"}
    made = client.post(f"/teams/{team.id}/invitations", json=body, headers=headers_for(owner))
    assert made.status_code == 201, made.text
    entry = db_session.scalars(select(AuditLog).where(AuditLog.team_id == team.id)).one()
    assert entry.details["person"] == "s***@example.com"


def test_old_rows_go_away_and_young_ones_stay(db_session: Session) -> None:
    owner = make_user(db_session)
    team = make_team(db_session, {owner: "OWNER"})
    now = datetime.now(UTC)

    def bucket(age: timedelta) -> RateLimitBucket:
        return RateLimitBucket(key=f"ip:{uuid.uuid4()}", window_start=now - age, count=1)

    def invitation(ended: timedelta) -> TeamInvitation:
        return TeamInvitation(
            team_id=team.id,
            email="x@example.com",
            role="VIEWER",
            token_hash=uuid.uuid4().hex,
            invited_by=owner.id,
            expires_at=now - ended,
        )

    def token(ended: timedelta) -> ApiToken:
        return ApiToken(
            team_id=team.id,
            user_id=owner.id,
            name="t",
            prefix="cpt_x",
            token_hash=uuid.uuid4().hex,
            expires_at=now - ended,
        )

    db_session.add_all([bucket(timedelta(days=2)), bucket(timedelta(hours=1))])
    db_session.add_all([invitation(timedelta(days=31)), invitation(timedelta(days=2))])
    db_session.add_all([token(timedelta(days=91)), token(timedelta(days=-1))])
    db_session.commit()

    gone = housekeeping.tidy(db_session)
    assert gone["rate_limits"] >= 1
    assert (gone["invitations"], gone["api_tokens"]) == (1, 1)
    assert set(housekeeping.tidy(db_session).values()) == {0}
    for model in (TeamInvitation, ApiToken):
        assert db_session.scalar(select(func.count()).where(model.team_id == team.id)) == 1


# ───────────────────────── size of requests ─────────────────────────
def test_a_request_that_is_too_large_is_refused(client: TestClient, db_session: Session) -> None:
    h = {**headers_for(make_user(db_session)), "Content-Type": "application/json"}
    said = client.post("/teams", content=b"x" * (MAX_BODY_BYTES + 1), headers=h)
    assert (said.status_code, said.json()["error"]["code"]) == (413, "TOO_LARGE")

    def unsaid() -> Iterator[bytes]:
        for _ in range(MAX_BODY_BYTES // 100_000 + 1):
            yield b"x" * 100_000

    answer = client.post("/teams", content=unsaid(), headers=h)
    assert (answer.status_code, answer.json()["error"]["code"]) == (413, "TOO_LARGE")
