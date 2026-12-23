"""The second lock between teams: what is left when a service forgets to ask for the team."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import Table, delete, event, func, insert, select, text, update
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.db import tenancy
from app.db.base import Base
from app.db.tenancy import act_for, act_for_nobody, beyond_own_teams
from app.models import (
    AuditLog,
    Deployment,
    DeploymentStep,
    Environment,
    Project,
    StaffUser,
    Team,
    TeamMember,
    User,
)
from app.models.user import TokenAccess
from tests.deploy_world import World, build_world
from tests.factories import make_project, make_team, make_user
from tests.fakes import FakeGitHub

TABLES: dict[str, Table] = dict(Base.metadata.tables)


@pytest.fixture
def world(
    client: Any, db_session: Session, fake_github: FakeGitHub, monkeypatch: pytest.MonkeyPatch
) -> Iterator[World]:
    world = build_world(client, db_session, fake_github, monkeypatch)
    world.deploy()
    yield world
    act_for_nobody(db_session)


@pytest.fixture
def stranger(world: World) -> User:
    user = make_user(world.db, "Stranger")
    team = make_team(world.db, {user: "OWNER"}, name="Another team")
    make_project(world.db, team, name="another")
    world.db.commit()
    return user


# ───────────────────────── every table has a rule ─────────────────────────
def test_every_table_says_whose_it_is() -> None:
    """A new table fails here until somebody decided. It then needs its policy in a migration."""
    groups = [tenancy.BY_TEAM, set(tenancy.THROUGH), tenancy.OTHERS, tenancy.SHARED, tenancy.CLOSED]
    assert set().union(*groups) == set(TABLES)
    assert sum(len(group) for group in groups) == len(TABLES)
    # nothing with a team is called shared
    for name, table in TABLES.items():
        if "team_id" in table.c:
            assert name in tenancy.BY_TEAM | tenancy.OTHERS | tenancy.CLOSED, name
    for name, (column, parent) in tenancy.THROUGH.items():
        (key,) = TABLES[name].c[column].foreign_keys
        assert key.column.table.name == parent


def test_the_database_has_these_rules(world: World) -> None:
    db = world.db
    ruled = set(
        db.scalars(
            text(
                "SELECT tablename FROM pg_policies WHERE policyname = 'own_teams' "
                "AND permissive = 'RESTRICTIVE' AND roles = '{cloudpilot_person}' AND cmd = 'ALL' "
                "AND with_check IS NOT NULL"
            )
        )
    )
    assert ruled == tenancy.BY_TEAM | set(tenancy.THROUGH) | tenancy.OTHERS
    locked = text("SELECT relname FROM pg_class WHERE relrowsecurity AND relkind = 'r'")
    assert set(db.scalars(locked)) == ruled
    # and nothing at all on what no request of a person reads
    granted = set(
        db.scalars(
            text(
                "SELECT table_name FROM information_schema.role_table_grants "
                "WHERE grantee = 'cloudpilot_person'"
            )
        )
    )
    assert granted == set(TABLES) - tenancy.CLOSED


# ───────────────────────── what a forgotten filter shows ─────────────────────────
def test_a_query_without_a_team_shows_only_ones_own(world: World, stranger: User) -> None:
    db = world.db

    def everything() -> dict[str, int]:
        models = (Team, TeamMember, Project, Environment, Deployment, DeploymentStep, AuditLog)
        return {m.__name__: db.scalar(select(func.count()).select_from(m)) or 0 for m in models}

    before = everything()
    assert before["Team"] >= 2
    act_for(db, stranger)
    mine = everything()
    assert (mine["Team"], mine["TeamMember"], mine["Project"]) == (1, 1, 1)
    assert mine["Environment"] == mine["Deployment"] == mine["DeploymentStep"] == 0
    # the next transaction is of the same person
    db.commit()
    assert everything() == mine
    act_for(db, world.owner)
    assert everything()["DeploymentStep"] > 0
    act_for_nobody(db)
    assert everything() == before


def test_nothing_of_another_team_is_changed_or_written(world: World, stranger: User) -> None:
    db, project_id, team_id, me = world.db, world.project.id, world.team.id, stranger.id
    act_for(db, stranger)
    changed = db.execute(update(Project).where(Project.id == project_id).values(name="taken"))
    assert changed.rowcount == 0  # type: ignore[attr-defined]
    assert db.execute(delete(TeamMember)).rowcount == 1  # type: ignore[attr-defined]
    joining = insert(TeamMember).values(team_id=team_id, user_id=me, role="OWNER")
    with pytest.raises(ProgrammingError, match="row-level security"), db.begin_nested():
        db.execute(joining)
    with pytest.raises(ProgrammingError, match="permission denied"), db.begin_nested():
        db.scalar(select(StaffUser.id))


def test_a_key_counts_in_its_own_team_only(world: World, stranger: User) -> None:
    db = world.db
    db.add(TeamMember(team_id=world.team.id, user_id=stranger.id, role="VIEWER"))
    db.commit()
    act_for(db, stranger)
    assert db.scalar(select(func.count()).select_from(Project)) == 2
    stranger.token = TokenAccess(
        id=uuid.uuid4(), team_id=world.team.id, permissions=frozenset({"view"}), name="ci"
    )
    act_for(db, stranger)
    assert list(db.scalars(select(Project.id))) == [world.project.id]
    stranger.token = None


def test_a_few_lines_can_leave_the_role_and_come_back(world: World, stranger: User) -> None:
    db = world.db

    def seen() -> int:
        return db.scalar(select(func.count()).select_from(Project)) or 0

    everywhere = seen()
    with beyond_own_teams(db, "nobody is asking"):
        assert seen() == everywhere
    act_for(db, stranger)
    with beyond_own_teams(db, "a test"):
        assert seen() == everywhere
        db.commit()
        assert seen() == everywhere
    assert seen() == 1
    with pytest.raises(RuntimeError), beyond_own_teams(db, "a test"):
        raise RuntimeError
    assert seen() == 1


def test_a_request_leaves_nothing_behind(world: World) -> None:
    """Connections go back into a pool: the next one who gets it is somebody else."""
    engine = world.db.get_bind().engine
    with Session(engine) as db:
        db.info["acts_for"] = (str(uuid.uuid4()), "")
        assert db.scalar(text("SELECT current_user")) == tenancy.ROLE
        db.info.clear()
        db.rollback()
        assert db.scalar(text("SELECT current_user")) != tenancy.ROLE
        assert db.scalar(text("SELECT current_setting('cloudpilot.person', true)")) in (None, "")


def test_every_request_of_a_person_takes_the_role(world: World) -> None:
    """The one place where a request finds out who asks is the one that takes the role."""
    roles: list[str] = []

    def note(connection: Any, clause: Any, *_: Any) -> None:
        if "FROM projects" in str(clause):
            roles.append(world.db.info.get("acts_for", ("", ""))[0])

    engine = world.db.get_bind().engine
    event.listen(engine, "before_execute", note)
    try:
        assert world.get(f"/projects?team_id={world.team.id}")
    finally:
        event.remove(engine, "before_execute", note)
    assert set(roles) == {str(world.owner.id)}
