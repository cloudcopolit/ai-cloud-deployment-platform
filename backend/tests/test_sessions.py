"""Sessions of people: how long they last, what keeps them alive, what ends them (ADR-065)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.one_time_secrets import digest
from app.core.security import ACCESS_COOKIE, BACKGROUND_HEADER
from app.integrations import github
from app.models import User, UserSession
from app.modules.auth.return_to import page_of_ours
from app.modules.auth.router import STATE_COOKIE
from tests.factories import FRONTEND, headers_for, make_team, make_user, session_key

ORIGIN = {"Origin": FRONTEND}


def _row(db: Session, key: str) -> UserSession:
    return db.scalars(select(UserSession).where(UserSession.key_hash == digest(key))).one()


def _me(client: TestClient, key: str, **headers: str) -> int:
    client.cookies.set(ACCESS_COOKIE, key)
    return client.get("/auth/me", headers=headers).status_code


@pytest.fixture
def key(db_session: Session) -> str:
    return session_key(make_user(db_session))


class TestHowLong:
    def test_only_a_hash_of_the_key_is_stored(self, db_session: Session, key: str) -> None:
        assert key.startswith("cpu_")
        assert key not in repr(_row(db_session, key).__dict__)

    @pytest.mark.parametrize(
        ("change", "status"),
        [
            pytest.param({"used_at": timedelta(minutes=-59)}, 200, id="59 minutes of nothing"),
            pytest.param({"used_at": timedelta(minutes=-61)}, 401, id="more than an hour"),
            pytest.param({"expires_at": timedelta(seconds=-1)}, 401, id="twelve hours are over"),
            pytest.param({"ended_at": timedelta(0)}, 401, id="somebody ended it"),
        ],
    )
    def test_ends(
        self,
        client: TestClient,
        db_session: Session,
        key: str,
        change: dict[str, timedelta],
        status: int,
    ) -> None:
        row = _row(db_session, key)
        for name, delta in change.items():
            setattr(row, name, datetime.now(UTC) + delta)
        db_session.commit()

        assert _me(client, key) == status

    def test_what_a_person_does_keeps_it_alive_a_page_that_refreshes_itself_does_not(
        self, client: TestClient, db_session: Session, key: str
    ) -> None:
        row = _row(db_session, key)
        before = row.used_at = datetime.now(UTC) - timedelta(minutes=30)
        db_session.commit()

        assert _me(client, key, **{BACKGROUND_HEADER: "1"}) == 200
        db_session.refresh(row)
        assert row.used_at == before

        assert _me(client, key) == 200
        db_session.refresh(row)
        assert row.used_at > before

    def test_using_it_never_moves_the_last_end(
        self, client: TestClient, db_session: Session, key: str
    ) -> None:
        end = _row(db_session, key).expires_at
        _me(client, key)
        db_session.expire_all()
        assert _row(db_session, key).expires_at == end

    @pytest.mark.parametrize("wrong", ["", "cpu_", "cpu_" + "a" * 43, "x" * 200, "cpt_abc"])
    def test_an_unknown_key_is_nobody(self, client: TestClient, wrong: str) -> None:
        assert _me(client, wrong) == 401


class TestEnding:
    def test_signing_out_ends_it_on_the_server_too(self, client: TestClient, key: str) -> None:
        client.cookies.set(ACCESS_COOKIE, key)
        assert client.post("/auth/logout", headers=ORIGIN).status_code == 204
        assert _me(client, key) == 401

    def test_everywhere(self, client: TestClient, db_session: Session) -> None:
        user, other = make_user(db_session), make_user(db_session)
        phone, laptop, stranger = session_key(user), session_key(user), session_key(other)
        client.cookies.set(ACCESS_COOKIE, laptop)

        response = client.post("/auth/logout-everywhere", headers=ORIGIN)

        assert response.status_code == 204
        assert "Max-Age=0" in response.headers["set-cookie"]
        assert [_me(client, k) for k in (phone, laptop, stranger)] == [401, 401, 200]

    def test_a_token_cannot_end_the_sessions_of_its_person(
        self, client: TestClient, db_session: Session
    ) -> None:
        user = make_user(db_session)
        team = make_team(db_session, {user: "OWNER"})
        token = client.post(
            f"/teams/{team.id}/tokens",
            json={"name": "ci"},
            headers=headers_for(user),
        ).json()["token"]
        client.cookies.clear()

        response = client.post(
            "/auth/logout-everywhere", headers={"Authorization": f"Bearer {token}"}
        )

        assert response.status_code == 403

    def test_closing_the_account_ends_all(self, client: TestClient, db_session: Session) -> None:
        user = make_user(db_session)
        phone = session_key(user)
        assert client.delete("/auth/me", headers=headers_for(user)).status_code == 204
        assert _me(client, phone) == 401

    def test_a_new_sign_in_ends_the_session_this_browser_had(
        self, client: TestClient, db_session: Session
    ) -> None:
        user = make_user(db_session)
        old = session_key(user)
        client.cookies.set(ACCESS_COOKIE, old)
        new = client.post(
            "/auth/dev-login", json={"github_user_id": user.github_user_id}, headers=ORIGIN
        ).json()["access_token"]
        client.cookies.clear()
        assert [_me(client, k) for k in (old, new)] == [401, 200]


class TestTheWayBack:
    @pytest.mark.parametrize(
        "path",
        [
            "/dashboard",
            "/projects/0b8f7f0e-0000-4000-8000-000000000001/deployments/1?tab=logs",
            "/team/1?tab=audit&action=DEPLOYMENT_APPROVED",
            "/signed-in",
        ],
    )
    def test_a_page_of_ours(self, path: str) -> None:
        assert page_of_ours(path) == path

    @pytest.mark.parametrize(
        "path",
        [
            None,
            "",
            "dashboard",
            "//evil.example",
            "/\\evil.example",
            "/%2f%2fevil.example",
            "https://evil.example/dashboard",
            "/dashboard@evil.example",
            "/dashboardx",
            "/dashboard\r\nSet-Cookie: a=b",
            "/dashboard#x",
            "/login",
            "/projects/" + "a" * 600,
        ],
    )
    def test_anything_else_leads_to_the_start(self, path: str | None) -> None:
        assert page_of_ours(path) == "/dashboard"

    @pytest.fixture
    def signs_in(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(github, "exchange_code_for_token", lambda code: "gho_test")
        profile = github.GitHubProfile(github_id="7", name="N", email=None, avatar_url=None)
        monkeypatch.setattr(github, "fetch_profile", lambda token: profile)

    @pytest.mark.usefixtures("signs_in")
    @pytest.mark.parametrize(
        ("wanted", "reached"),
        [("/projects/1/deployments/2?tab=plan", "/projects/1/deployments/2?tab=plan")]
        + [(evil, "/dashboard") for evil in ("//evil.example", "https://evil.example")],
    )
    def test_through_github_and_back(
        self, client: TestClient, db_session: Session, wanted: str, reached: str
    ) -> None:
        start = client.get("/auth/github/login", params={"next": wanted}, follow_redirects=False)
        location = start.headers["location"]
        assert "evil" not in location  # GitHub learns nothing of it
        assert "projects" not in location
        state = location.split("state=")[1].split("&")[0]

        end = client.get(
            "/auth/github/callback", params={"code": "c", "state": state}, follow_redirects=False
        )

        assert end.headers["location"] == f"{FRONTEND}{reached}"
        assert db_session.scalars(select(User).where(User.github_user_id == "7")).one()

    @pytest.mark.usefixtures("signs_in")
    def test_a_forged_cookie_cannot_lead_away(
        self, client: TestClient, db_session: Session
    ) -> None:
        client.cookies.set(STATE_COOKIE, "s|https://evil.example/")
        end = client.get(
            "/auth/github/callback", params={"code": "c", "state": "s"}, follow_redirects=False
        )
        assert end.headers["location"] == f"{FRONTEND}/dashboard"
