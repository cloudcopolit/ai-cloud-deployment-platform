"""`python -m app.db.release`: what the database needs before the processes of a new version start:
its tables, the plans, the guide's passages, and the console's own role. One process runs it for
each release; the others wait (app.db.wait). Safe to run again."""

from __future__ import annotations

from alembic import command
from alembic.config import Config
from psycopg import Connection, sql
from sqlalchemy import Engine, make_url, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.seed import seed_reference_data
from app.db.session import engine
from app.db.wait import ALEMBIC_INI
from app.knowledge.store import sync
from app.ops.grants import statements


def console_role(database: Engine, url: str) -> None:
    """The role the operations console signs in with, and exactly the rights it has in this
    version. The password travels and is stored only as a SCRAM verifier."""
    wanted = make_url(url)
    role, password = wanted.username or "", str(wanted.password or "")
    grants = statements(role)  # also refuses a name that is not one
    with database.begin() as connection:
        exists = connection.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role})
        if not exists:
            connection.exec_driver_sql(f"CREATE ROLE {role} LOGIN")
        raw = connection.connection.driver_connection
        if not isinstance(raw, Connection):  # pragma: no cover - the only driver we install
            raise TypeError("psycopg is needed to set a password")
        verifier = raw.pgconn.encrypt_password(
            password.encode(), role.encode(), b"scram-sha-256"
        ).decode()
        raw.execute(
            sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(role), sql.Literal(verifier)
            )
        )
        for statement in grants:
            connection.exec_driver_sql(statement)


def prepare() -> None:
    command.upgrade(Config(str(ALEMBIC_INI)), "head")
    with Session(engine) as db:
        seed_reference_data(db)  # without plans a team would have no limits at all
        written, gone = sync(db)
    print(f"knowledge: {written} passage(s) written, {gone} removed")
    if settings.ops_database_url:
        console_role(engine, settings.ops_database_url)
        print("the console's role has the rights of this version")


if __name__ == "__main__":  # pragma: no cover
    prepare()
