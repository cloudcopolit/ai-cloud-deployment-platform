"""Every decision names who took it, with what, and in whose words (P0-3, P0-4)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import audit
from app.core.actors import Actors
from app.models import AuditLog, TeamMember, User
from tests.deploy_world import World, build_world
from tests.factories import headers_for, make_user
from tests.fakes import FakeGitHub


@pytest.fixture
def world(
    client: Any, db_session: Session, fake_github: FakeGitHub, monkeypatch: pytest.MonkeyPatch
) -> World:
    return build_world(client, db_session, fake_github, monkeypatch)


def _join(world: World, role: str) -> User:
    user = make_user(world.db, role.title())
    world.db.add(TeamMember(team_id=world.team.id, user_id=user.id, role=role))
    world.db.commit()
    return user


def _planned(world: World) -> tuple[str, dict[str, str]]:
    path = f"/deployments/{world.deploy()['id']}"
    world.run("source")
    world.run("plan")
    return path, {"plan_hash": world.get(path)["plan_hash"]}


def _as(world: World, user: User, path: str) -> Any:
    return world.client.get(path, headers=headers_for(user)).json()


def test_a_person_decides(world: World) -> None:
    approver = _join(world, "APPROVER")
    path, plan = _planned(world)
    body = plan | {"decision": "APPROVED", "reason": "  looks right  "}
    world.client.post(f"{path}/approve", json=body, headers=headers_for(approver))

    seen = _as(world, approver, path)

    assert seen["approval"]["by"] == {
        "kind": "person",
        "name": approver.name,
        "token": None,
        "you": True,
    }
    assert seen["approval"]["reason"] == "looks right"
    assert seen["requested_by"]["name"] == world.owner.name
    assert world.get(path)["approval"]["by"]["you"] is False


def test_a_token_decides_for_its_person(world: World) -> None:
    tokens = f"/teams/{world.team.id}/tokens"
    scopes = {"name": "ci-release", "scopes": ["read", "deploy", "approve"]}
    key = world.post(tokens, scopes, 201)["token"]
    by_token = {"Authorization": f"Bearer {key}"}
    asked = {
        "environment_id": str(world.environment.id),
        "architecture_version_id": world.version_id,
    }
    project = f"/projects/{world.project.id}/deployments"
    made = world.client.post(project, json=asked, headers=by_token).json()
    world.run("source")
    world.run("plan")
    path = f"/deployments/{made['id']}"
    decision = {"decision": "APPROVED", "plan_hash": world.get(path)["plan_hash"]}
    answer = world.client.post(f"{path}/approve", json=decision, headers=by_token)
    assert answer.status_code == 200, answer.text

    seen = world.get(path)
    token = {"kind": "token", "name": world.owner.name, "token": "ci-release", "you": True}
    assert (seen["requested_by"], seen["approval"]["by"]) == (token, token)
    entries = {entry["action"]: entry["actor"] for entry in world.get(f"{path}/audit")}
    assert entries["DEPLOYMENT_APPROVED"] == token
    assert entries["PLAN_CREATED"]["kind"] == "cloudpilot"
    [listed] = world.get(project)
    assert listed["requested_by"] == token
    log = world.get(f"/teams/{world.team.id}/audit")["entries"]
    assert "ci-release" in {entry["actor_token"] for entry in log}
    assert audit.verify_chain(world.db, world.team.id)


def test_the_note_about_a_token_cannot_be_removed_unseen(world: World) -> None:
    info = audit.RequestInfo(token="ci-release")
    for request in (info, None):
        audit.record(
            world.db,
            team_id=world.team.id,
            action="TEST",
            target_type="team",
            actor_user_id=world.owner.id,
            request=request,
        )
    world.db.commit()
    assert audit.verify_chain(world.db, world.team.id)
    world.db.execute(text("ALTER TABLE audit_logs DISABLE TRIGGER USER"))
    world.db.execute(text("UPDATE audit_logs SET actor_token = NULL WHERE actor_token IS NOT NULL"))
    world.db.expire_all()
    assert not audit.verify_chain(world.db, world.team.id)


def test_entries_from_before_keep_their_hash(world: World) -> None:
    """The hash was made of these fields and nothing else."""
    old = {
        "team_id": str(world.team.id),
        "actor_user_id": str(world.owner.id),
        "action": "OLD",
        "target_type": "team",
        "target_id": None,
        "plan_hash": None,
        "details": {"a": 1},
    }
    prev = audit.record(world.db, team_id=world.team.id, action="FIRST", target_type="team")
    world.db.add(
        AuditLog(
            team_id=world.team.id,
            actor_user_id=world.owner.id,
            action="OLD",
            target_type="team",
            details={"a": 1},
            prev_hash=prev.entry_hash,
            entry_hash=audit.entry_hash_of(prev.entry_hash, old),
            created_at=datetime.now(UTC),
        )
    )
    world.db.commit()
    assert audit.verify_chain(world.db, world.team.id)


@pytest.mark.parametrize("reason", [None, "", "  ", "no"])
def test_a_rejection_needs_words(world: World, reason: str | None) -> None:
    path, plan = _planned(world)
    refused = world.post(f"{path}/approve", plan | {"decision": "REJECTED", "reason": reason}, 422)
    assert "Write why you reject this plan" in str(refused)
    assert world.get(path)["status"] == "AWAITING_APPROVAL"


def test_the_words_are_kept_as_written(world: World) -> None:
    path, plan = _planned(world)
    words = "The queue lives in this cache. Empty it first."
    world.post(f"{path}/approve", plan | {"decision": "REJECTED", "reason": words})
    assert world.get(path)["approval"]["reason"] == words
    [entry] = [e for e in world.get(f"{path}/audit") if e["action"] == "DEPLOYMENT_REJECTED"]
    assert entry["details"]["reason"] == words


def test_in_a_restricted_environment_everyone_sees_who_and_when_but_not_why(world: World) -> None:
    viewer = _join(world, "VIEWER")
    path, plan = _planned(world)
    world.post(f"{path}/approve", plan | {"decision": "APPROVED", "reason": "secret plan"})
    environment = f"/environments/{world.environment.id}"
    world.client.patch(environment, json={"restricted": True}, headers=world.h)

    approval = _as(world, viewer, path)["approval"]

    assert approval["by"]["name"] == world.owner.name
    assert approval["decided_at"]
    assert approval["reason"] is None


def test_somebody_who_left_has_no_name(db_session: Session) -> None:
    reader, gone = make_user(db_session), make_user(db_session)
    gone.name = gone.email = gone.github_login = None
    db_session.flush()
    actors = Actors(db_session, [gone.id, None], reader)
    assert (actors.of(gone.id).kind, actors.of(gone.id).name) == ("person", None)
    assert actors.of(None).kind == "cloudpilot"
    assert actors.of(gone.id, by_rule=True).kind == "rule"
