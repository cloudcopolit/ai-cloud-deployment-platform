"""The operations console, as its staff use it: requests run as the console's own database role."""

import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import StaffUser
from app.ops import github_org
from app.ops.grants import statements
from app.ops.main import app as ops_app
from app.ops.session import COOKIE, sign_in
from app.ops.settings import ops_settings

ROLE = "cloudpilot_ops_test"
CONSOLE = {"Origin": ops_settings.url}
WHY = {"reason": "Ticket 4711"}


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
