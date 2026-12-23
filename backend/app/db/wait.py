"""`python -m app.db.wait`: return when the database has the tables of this version. For processes
that start next to the one that migrates."""

from __future__ import annotations

import sys
import time
from pathlib import Path

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine
from sqlalchemy.exc import OperationalError

from app.db.session import engine

ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"


def is_current(database: Engine) -> bool:
    """Also true when the database is ahead: during a release, new and old processes run side by
    side, and migrations keep working for the version before."""
    script = ScriptDirectory.from_config(Config(str(ALEMBIC_INI)))
    try:
        with database.connect() as connection:
            there = MigrationContext.configure(connection).get_current_revision()
    except OperationalError:
        return False
    if there is None:
        return False
    known = {revision.revision for revision in script.walk_revisions()}
    return there == script.get_current_head() or there not in known


def wait(database: Engine, *, seconds: float = 600, every: float = 3) -> bool:
    end = time.monotonic() + seconds
    while not is_current(database):
        if time.monotonic() >= end:
            return False
        time.sleep(every)
    return True


if __name__ == "__main__":  # pragma: no cover
    if not wait(engine):
        print("the database never got the tables of this version", file=sys.stderr)
        sys.exit(1)
