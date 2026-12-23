"""Roles are names for permissions. The table is written out here on purpose: a change to it has
to be a decision, not a side effect."""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.core.permissions import EVERYTHING, ROLES
from app.models import RoleOverride, TeamMember, User
from tests.deploy_world import World, build_world
from tests.factories import headers_for, make_environment, make_user
from tests.fakes import FakeGitHub

TABLE = {
    "VIEWER": {"view", "details"},
    "BILLING": {"view", "billing"},
    "APPROVER": {"view", "details", "approve"},
    "DEVELOPER": {"view", "details", "develop", "deploy", "variables"},
    "ADMIN": set(EVERYTHING) - {"own", "billing"},
    "OWNER": set(EVERYTHING),
}


def test_the_table_of_roles() -> None:
    assert {role: set(permissions) for role, permissions in ROLES.items()} == TABLE


@pytest.fixture
def world(
    client: Any, db_session: Session, fake_github: FakeGitHub, monkeypatch: pytest.MonkeyPatch
) -> World:
    return build_world(client, db_session, fake_github, monkeypatch)


def join(world: World, role: str) -> User:
    user = make_user(world.db, role.title())
    world.db.add(TeamMember(team_id=world.team.id, user_id=user.id, role=role))
    world.db.commit()
    return user


def exception(world: World, user: User, role: str, *, here: bool) -> None:
    world.db.add(
        RoleOverride(
            team_id=world.team.id,
            user_id=user.id,
            project_id=world.project.id,
            environment_id=world.environment.id if here else None,
            role=role,
            created_by=world.owner.id,
        )
    )
    world.db.commit()


def status(world: World, user: User, method: str, path: str, body: Any = None) -> int:
    response = world.client.request(method, path, json=body, headers=headers_for(user))
    return response.status_code


# ───────────────────────── one team, several people ─────────────────────────
def test_a_developer_asks_and_an_approver_decides(world: World) -> None:
    developer, approver = join(world, "DEVELOPER"), join(world, "APPROVER")
    body = {
        "environment_id": str(world.environment.id),
        "architecture_version_id": world.version_id,
    }
    path = f"/projects/{world.project.id}/deployments"
    assert status(world, approver, "POST", path, body) == 403
    made = world.client.post(path, json=body, headers=headers_for(developer)).json()
    world.run("source")
    world.run("plan")
    deployment = f"/deployments/{made['id']}"
    plan = world.get(deployment)["plan_hash"]
    decision = {"decision": "APPROVED", "plan_hash": plan}
    assert status(world, developer, "POST", f"{deployment}/approve", decision) == 403
    assert status(world, approver, "POST", f"{deployment}/approve", decision) == 200
    # the one who asked starts it; somebody who only looks does not
    assert status(world, join(world, "VIEWER"), "POST", f"{deployment}/apply") == 403
    assert status(world, developer, "POST", f"{deployment}/apply") == 200


def test_two_people_where_the_environment_asks_for_it(world: World) -> None:
    path = f"/environments/{world.environment.id}"
    changed = world.client.patch(path, json={"four_eyes": True}, headers=world.h).json()
    assert changed["four_eyes"] is True
    created = world.deploy()
    world.run("source")
    world.run("plan")
    plan = world.get(f"/deployments/{created['id']}")["plan_hash"]
    decision = {"decision": "APPROVED", "plan_hash": plan}
    address = f"/deployments/{created['id']}/approve"
    assert "needs two people" in world.post(address, decision, 403)["error"]["message"]
    admin = join(world, "ADMIN")
    assert status(world, admin, "PATCH", path, {"four_eyes": False}) == 403
    assert status(world, admin, "POST", address, decision) == 200


def test_whoever_asked_may_still_say_no(world: World) -> None:
    world.environment.four_eyes = True
    created = world.deploy()
    world.run("source")
    world.run("plan")
    plan = world.get(f"/deployments/{created['id']}")["plan_hash"]
    refused = world.post(
        f"/deployments/{created['id']}/approve",
        {"decision": "REJECTED", "plan_hash": plan, "reason": "Not today."},
    )
    assert refused["status"] == "REJECTED"


# ───────────────────────── exceptions ─────────────────────────
def test_the_closest_exception_counts(world: World) -> None:
    user = join(world, "DEVELOPER")
    variables = f"/environments/{world.environment.id}/variables"
    assert status(world, user, "PUT", variables, {}) == 200
    exception(world, user, "VIEWER", here=False)
    assert status(world, user, "PUT", variables, {}) == 403
    exception(world, user, "ADMIN", here=True)
    assert status(world, user, "PUT", variables, {}) == 200
    # and only there
    other = make_environment(world.db, world.project, world.account, name="other")
    world.db.commit()
    assert status(world, user, "PUT", f"/environments/{other.id}/variables", {}) == 403


def test_a_restricted_environment_shows_only_that_it_exists(world: World) -> None:
    world.release()
    developer = join(world, "DEVELOPER")
    path = f"/environments/{world.environment.id}"
    listed = f"/projects/{world.project.id}/deployments"
    world.client.patch(path, json={"restricted": True}, headers=world.h)
    seen = world.client.get(path, headers=headers_for(developer)).json()
    assert seen["permissions"] == ["view"]
    assert status(world, developer, "GET", f"{path}/variables") == 403
    deployment = world.client.get(listed, headers=headers_for(developer)).json()[0]
    address = f"/deployments/{deployment['id']}"
    hidden = world.client.get(address, headers=headers_for(developer)).json()
    assert hidden["details_hidden"] is True
    assert (hidden["resources"], hidden["outputs"]) == ([], None)
    assert not any(step["output_data"] for step in hidden["steps"])
    assert status(world, developer, "GET", f"{address}/audit") == 403

    exception(world, developer, "DEVELOPER", here=True)
    shown = world.client.get(address, headers=headers_for(developer)).json()
    assert shown["details_hidden"] is False
    assert any(step["output_data"] for step in shown["steps"])
    assert world.get(address)["details_hidden"] is False  # admins always see it


def test_somebody_for_invoices_sees_no_names_of_variables(world: World) -> None:
    accountant = join(world, "BILLING")
    path = f"/environments/{world.environment.id}"
    assert status(world, accountant, "GET", path) == 200
    assert status(world, accountant, "GET", f"{path}/variables") == 403
