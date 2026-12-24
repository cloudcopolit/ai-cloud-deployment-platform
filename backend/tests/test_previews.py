"""A copy of an environment for each pull request: who gets one, what it may cost and see, and that
nothing of it stays."""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.deploy import delivery as runner_side
from app.deploy import jobs
from app.jobs import delivery as worker_side
from app.jobs import previews
from app.models import (
    Approval,
    AuditLog,
    Delivery,
    Deployment,
    Environment,
    Repository,
    RepositoryAnalysis,
    Team,
    TeamMember,
)
from tests.deploy_world import FakeWorkspace, World, build_world
from tests.factories import headers_for, make_user, run_queued_job_inline
from tests.fakes import FakeGitHub, FakeRepo
from tests.server_world import join_server, use_keys

SECRET = "webhook-test-secret"
ON = {"on": True, "days": 2}


@pytest.fixture
def world(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[World]:
    monkeypatch.setattr(settings, "github_webhook_secret", SECRET)
    use_keys(monkeypatch)
    made = build_world(client, db_session, fake_github, monkeypatch)
    made.release()
    yield made
    FakeWorkspace.reset()


def remote(world: World) -> FakeRepo:
    [repo] = world.github.repos.values()
    return repo


def rule(world: World, status: int = 200, environment: Any = None, **values: Any) -> Any:
    where = f"/environments/{environment or world.environment.id}/previews"
    answer = world.client.put(where, json=ON | values, headers=world.h)
    assert answer.status_code == status, answer.text
    return answer.json()


def seen(world: World, environment: Any = None) -> Any:
    return world.get(f"/environments/{environment or world.environment.id}/previews")


def pull(world: World, number: int, text: str = "# new\n", **more: Any) -> str:
    """Push to the branch of a pull request, and open it if it is not open yet."""
    branch = f"feature-{number}"
    files = remote(world).files[remote(world).commits["main"][0]["sha"]]
    sha = remote(world).add_commit(branch, f"work {text}", {**files, "notes.md": text})
    remote(world).open_pull(number, branch, **more)
    return sha


def look(world: World) -> None:
    world.db.execute(update(Environment).values(previews_checked_at=None))
    world.db.commit()
    previews.look(world.db, world.github.client())


def rounds(world: World, most: int = 14) -> None:
    """Both processes, until nobody has anything to do."""
    db = world.db
    for _ in range(most):
        db.execute(update(Delivery).values(next_at=previews.now() - timedelta(seconds=1)))
        db.commit()
        worked = worker_side.advance(db, world.github.client())
        queued = db.scalar(
            select(RepositoryAnalysis.id).where(RepositoryAnalysis.status == "QUEUED").limit(1)
        )
        if queued is not None:
            run_queued_job_inline(db, world.github, queued)
        worked |= runner_side.start_next(db)
        for table in (jobs.WORKER_JOBS, jobs.RUNNER_JOBS):
            waiting = db.scalar(
                select(Deployment.status).where(Deployment.status.in_(list(table))).limit(1)
            )
            if waiting is not None:
                world.run(table[waiting][0])
                worked = True
        if not worked:
            return


def one(world: World, **more: Any) -> Any:
    [found] = seen(world, **more)["previews"]
    return found


def copy_of(world: World, number: int) -> Environment:
    row = world.db.scalar(
        select(Environment)
        .where(Environment.preview["number"].as_integer() == number)
        .order_by(Environment.created_at.desc())
        .limit(1)
    )
    assert row is not None
    return row


# ───────────────────────── a pull request ─────────────────────────
def test_nothing_happens_until_an_admin_turns_it_on(world: World) -> None:
    pull(world, 7)
    look(world)
    assert seen(world)["previews"] == []
    assert seen(world)["rule"]["on"] is False
    assert not [r for r in world.github.requests if r.url.path.endswith("/pulls")]
    member = make_user(world.db, "Member")
    world.db.add(TeamMember(team_id=world.team.id, user_id=member.id, role="DEVELOPER"))
    world.db.commit()
    where = f"/environments/{world.environment.id}/previews"
    refused = world.client.put(where, json=ON, headers=headers_for(member))
    assert refused.status_code == 403


def test_a_pull_request_gets_a_copy_and_loses_it_with_its_end(world: World) -> None:
    saved = rule(world)
    assert saved["approved_by"] == world.owner.name
    assert 20 < saved["monthly_usd"] < 80
    first = pull(world, 7, title="Faster search")
    look(world)
    found = one(world)
    assert (found["name"], found["status"]) == ("pr-7", "preparing")
    assert found["pull_request"] == {
        "number": 7,
        "title": "Faster search",
        "branch": "feature-7",
        "head": first,
        "author": "sara",
    }
    assert found["pull_request_url"].endswith(f"{remote(world).name}/pull/7")

    rounds(world)
    found = one(world)
    assert (found["status"], found["url"]) == ("running", "https://d111.cloudfront.net")
    made = world.db.get_one(Deployment, uuid.UUID(found["deployment_id"]))
    copy = copy_of(world, 7)
    assert made.environment_id == copy.id
    assert made.config["variables"]["environment_id"] == str(copy.id)
    assert made.config["settings"]["monthly_budget_usd"] == 80
    # it moves in with the one it copies, so it is there in minutes and pays for no balancer
    assert made.config["variables"]["inside"]["vpc_id"] == "vpc-1"
    approval = world.db.scalar(select(Approval).where(Approval.deployment_id == made.id))
    assert approval is not None
    assert (approval.approved_by, approval.in_advance) == (world.owner.id, True)

    # a push brings the copy up to date and gives it more time
    copy.expires_at = previews.now() + timedelta(minutes=1)
    world.db.commit()
    second = pull(world, 7, "# newer\n")
    look(world)
    rounds(world)
    found = one(world)
    assert (found["pull_request"]["head"], found["status"]) == (second, "running")
    assert copy.expires_at > previews.now() + timedelta(days=1)

    [listed] = world.get(f"/projects/{world.project.id}/previews")
    assert (listed["name"], listed["copy_of"]) == ("pr-7", "dev")
    # nothing else of the product shows it as an environment
    names = [e["name"] for e in world.get(f"/projects/{world.project.id}/environments")]
    assert names == ["dev"]
    assert [e["environment"]["name"] for e in world.get("/overview")["environments"]] == ["dev"]

    remote(world).pulls.clear()
    look(world)
    assert one(world)["status"] == "ending"
    assert world.run("destroy") == "DESTROYED"
    look(world)
    assert seen(world)["previews"] == []
    assert copy.archived_at is not None
    assert copy.name.startswith("pr-7-")
    actions = world.db.scalars(
        select(AuditLog.action)
        .where(AuditLog.target_id == str(copy.id))
        .order_by(AuditLog.created_at)
    ).all()
    assert actions == ["PREVIEW_CREATED", "PREVIEW_ENDED", "ENVIRONMENT_ARCHIVED"]


def test_a_message_from_github_makes_it_look_at_once(world: World) -> None:
    rule(world)
    look(world)
    assert world.environment.previews_checked_at is not None
    assert previews.look(world.db, world.github.client()) == 0  # a minute ago
    about = {"id": remote(world).github_id, "private": False}
    body = json.dumps({"action": "opened", "repository": about}).encode()
    signature = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    headers = {"X-GitHub-Event": "pull_request", "X-Hub-Signature-256": signature}
    assert world.client.post("/webhooks/github", content=body, headers=headers).status_code == 202
    pull(world, 3)
    assert previews.look(world.db, world.github.client()) == 1
    assert one(world)["name"] == "pr-3"


def test_who_gets_one(world: World) -> None:
    rule(world, label="preview", branch="main", most=1)
    pull(world, 1)  # no label
    pull(world, 2, labels=("Preview",), into="release")
    pull(world, 3, labels=("preview",), head_repo={"id": 999})  # a fork
    pull(world, 4, labels=("preview",), head_repo=None)  # a fork that is gone
    look(world)
    assert seen(world)["previews"] == []
    pull(world, 5, labels=("Preview",))
    pull(world, 6, labels=("preview",))
    look(world)
    assert one(world)["name"] == "pr-6"  # the newest, and there is room for one
    rule(world, label="preview", most=2)
    look(world)
    assert {p["name"] for p in seen(world)["previews"]} == {"pr-5", "pr-6"}


# ───────────────────────── what it may see and cost ─────────────────────────
def test_secrets_stay_where_they_are_unless_an_admin_says_so(world: World) -> None:
    where = f"/environments/{world.environment.id}/variables"
    body = {
        "set": [
            {"name": "GREETING", "kind": "plain", "value": "hi"},
            {"name": "API_KEY", "kind": "secret", "value": "s3cret"},
        ]
    }
    assert world.client.put(where, json=body, headers=world.h).status_code == 200
    rule(world)
    pull(world, 7)
    look(world)
    rounds(world)
    copy = copy_of(world, 7)
    made = world.db.get_one(Deployment, uuid.UUID(one(world)["deployment_id"]))
    assert made.config["variables"]["environment"]["GREETING"] == "hi"
    assert made.config["variables"]["app_secret"] is None
    shown = world.get(f"/environments/{copy.id}/variables")["variables"]
    assert [v["name"] for v in shown] == ["GREETING"]

    rule(world, with_secrets=True)
    pull(world, 7, "# again\n")
    look(world)
    world.aws.calls.clear()
    rounds(world)
    made = world.db.get_one(Deployment, uuid.UUID(one(world)["deployment_id"]))
    secret = made.config["variables"]["app_secret"]
    assert secret["arn"] == world.environment.secret_arn
    assert secret["names"] == ["API_KEY"]
    # which versions stay is decided by the releases of the environment that owns the secret
    assert not world.aws.called("secretsmanager:UpdateSecretVersionStage")

    # and nothing about it can be changed in the copy
    for method, path, change in (
        ("PUT", "/variables", body),
        ("PATCH", "", {"settings": {"cpu": 4096}}),
        ("PUT", "/delivery", {"on_push": False}),
        ("PUT", "/previews", ON),
        ("POST", "/domain", {"name": "x.example.com"}),
    ):
        answer = world.client.request(
            method, f"/environments/{copy.id}{path}", json=change, headers=world.h
        )
        assert answer.status_code == 409, (path, answer.text)
        assert "change them there" in answer.json()["error"]["message"]

    remote(world).pulls.clear()
    look(world)
    world.run("destroy")
    assert not world.aws.called("secretsmanager:DeleteSecret")
    assert world.environment.secret_arn is not None


def test_a_copy_that_costs_too_much_is_not_made(world: World) -> None:
    rule(world, monthly_budget_usd=5)
    pull(world, 7)
    look(world)
    rounds(world)
    found = one(world)
    assert found["status"] == "failed"
    assert "rule" in found["reason"]


def test_when_the_admin_left_a_person_has_to_approve(world: World) -> None:
    rule(world)
    other = make_user(world.db, "Other")
    world.db.add(TeamMember(team_id=world.team.id, user_id=other.id, role="OWNER"))
    world.db.query(TeamMember).filter_by(user_id=world.owner.id).update({"role": "DEVELOPER"})
    world.db.commit()
    pull(world, 7)
    look(world)
    rounds(world)
    assert one(world)["status"] == "waits"
    # it is closed before anybody did
    remote(world).pulls.clear()
    look(world)
    look(world)
    assert seen(world)["previews"] == []


# ───────────────────────── its end ─────────────────────────
def test_its_time_ends_and_the_same_commit_does_not_come_back(world: World) -> None:
    rule(world)
    pull(world, 7)
    look(world)
    rounds(world)
    copy = copy_of(world, 7)
    kept = world.post(f"/environments/{copy.id}/keep")
    assert kept["status"] == "running"
    copy.expires_at = previews.now() - timedelta(seconds=1)
    world.db.commit()
    assert (
        "being removed"
        in world.post(f"/environments/{copy.id}/keep", status=409)["error"]["message"]
    )
    look(world)
    world.run("destroy")
    look(world)
    look(world)
    assert seen(world)["previews"] == []
    pull(world, 7, "# more\n")
    look(world)
    assert one(world)["name"] == "pr-7"


def test_a_push_saves_a_copy_that_still_stands(world: World) -> None:
    rule(world)
    pull(world, 7)
    look(world)
    rounds(world)
    copy = copy_of(world, 7)
    world.post(f"/environments/{copy.id}/end", status=202)
    pull(world, 7, "# wait\n")
    look(world)
    assert one(world)["status"] == "preparing"
    assert copy.expires_at is not None
    assert copy.expires_at > previews.now()
    # a push that comes while it is being removed fills it again afterwards
    rounds(world)
    world.post(f"/environments/{copy.id}/end", status=202)
    look(world)
    pull(world, 7, "# too late\n")
    look(world)
    assert one(world)["status"] == "ending"
    world.run("destroy")
    look(world)
    assert one(world)["status"] == "preparing"
    rounds(world)
    assert one(world)["status"] == "running"


def test_what_cannot_be_removed_is_tried_again(world: World) -> None:
    rule(world)
    pull(world, 7)
    look(world)
    rounds(world)
    copy = copy_of(world, 7)
    remote(world).pulls.clear()
    FakeWorkspace.fail = "destroy"
    look(world)
    assert world.run("destroy") == "DESTROY_FAILED"
    look(world)
    newest = world.db.scalar(select(Deployment).where(Deployment.environment_id == copy.id))
    assert newest is not None
    assert newest.status == "DESTROY_FAILED"  # not at once
    newest.completed_at = previews.now() - timedelta(hours=1)
    world.db.commit()
    FakeWorkspace.fail = None
    look(world)
    assert world.run("destroy") == "DESTROYED"
    look(world)
    assert seen(world)["previews"] == []


def test_turning_it_off_removes_them_all(world: World) -> None:
    rule(world)
    pull(world, 7)
    look(world)
    where = f"/environments/{world.environment.id}"
    world.post(f"{where}/destroy", {"confirm": "dev"})
    world.run("destroy")
    refused = world.client.delete(where, headers=world.h)
    assert refused.status_code == 409
    assert "still have copies" in refused.json()["error"]["message"]
    rule(world, on=False)
    look(world)
    look(world)
    assert seen(world)["previews"] == []
    assert world.client.delete(where, headers=world.h).status_code == 204


def test_when_github_does_not_answer_everything_stays(world: World) -> None:
    rule(world)
    pull(world, 7)
    look(world)
    world.github.fail_with = 500
    look(world)
    assert one(world)["status"] == "preparing"
    world.github.fail_with = None
    # staff paused the team: nothing new, and nothing is taken away for it
    world.db.execute(update(Team).values(paused_at=previews.now(), paused_reason="x"))
    world.db.commit()
    remote(world).pulls.clear()
    look(world)
    assert one(world)["status"] == "preparing"


def test_one_environment_of_a_project_is_copied(world: World) -> None:
    rule(world)
    body = {"name": "other", "aws_account_id": str(world.account.id)}
    other = world.post(f"/projects/{world.project.id}/environments", body, 201)
    refused = rule(world, 409, environment=other["id"])
    assert "a copy of dev already" in refused["error"]["message"]
    for path in ("keep", "end"):
        world.post(f"/environments/{other['id']}/{path}", status=404)


# ───────────────────────── a customer's own server, and the queue ─────────────────────────
def test_a_copy_on_a_server(world: World) -> None:
    vps = join_server(world)
    vps.release()
    where = f"/environments/{vps.environment_id}/variables"
    body = {"set": [{"name": "API_KEY", "kind": "secret", "value": "s3cret"}]}
    assert world.client.put(where, json=body, headers=world.h).status_code == 200
    saved = rule(world, environment=vps.environment_id, with_secrets=True)
    assert saved["monthly_usd"] is None
    pull(world, 7)
    look(world)
    rounds(world)
    copy = copy_of(world, 7)
    assert (str(copy.server_id), copy.server_port) == (vps.agent.server_id, 8081)
    order = vps.agent.order()
    # sealed for the environment it was given to, so the agent opens it under that name
    assert order["seal_context"] == vps.environment_id
    assert "API_KEY" in json.loads(order["plan"])["secrets"]
    vps.agent.finish(order)
    rounds(world)
    assert one(world, environment=vps.environment_id)["url"] == "http://8.8.4.4:8081"


def test_people_come_before_pull_requests(world: World) -> None:
    rule(world)
    pull(world, 7)
    look(world)
    copy = copy_of(world, 7)
    older = world.db.get_one(Deployment, uuid.UUID(world.deploy()["id"]))
    same = {c.name: getattr(older, c.name) for c in Deployment.__table__.columns}
    of_the_copy = {"id": uuid.uuid4(), "environment_id": copy.id}
    earlier = {"created_at": older.created_at - timedelta(hours=1)}
    world.db.add(Deployment(**{**same, **of_the_copy, **earlier}))
    world.db.commit()
    claimed = jobs.claim(world.db, "test", jobs.RUNNER_JOBS)
    assert claimed == (older.id, "plan")


def test_github_shows_the_copy_on_the_pull_request(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    plain = world.github.client
    monkeypatch.setattr(
        world.github, "client", lambda: plain(app_id="1", app_private_key=key.decode())
    )
    remote(world).app_installed = True
    world.db.execute(update(Repository).values(proven="WRITE"))
    rule(world)
    pull(world, 7)
    look(world)
    rounds(world)
    [shown] = remote(world).deployments
    assert (shown["environment"], shown["transient_environment"]) == ("pr-7", True)
    assert remote(world).deployment_states[-1]["environment_url"] == "https://d111.cloudfront.net"
    remote(world).pulls.clear()
    look(world)
    world.run("destroy")
    look(world)
    assert remote(world).deployment_states[-1]["state"] == "inactive"
