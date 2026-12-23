"""From a push to the running release: checks, analysis, design, approval, and the way back."""

from __future__ import annotations

import hashlib
import hmac
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.deploy import delivery as runner_side
from app.deploy import jobs, verify
from app.jobs import delivery as worker_side
from app.models import (
    Approval,
    AuditLog,
    Delivery,
    Deployment,
    Environment,
    Repository,
    RepositoryAnalysis,
    TeamMember,
)
from app.modules.delivery.progress import now
from tests.deploy_world import FakeWorkspace, World, build_world
from tests.factories import (
    FASTAPI_FILES,
    headers_for,
    make_user,
    run_queued_job_inline,
)
from tests.fakes import FakeGitHub, FakeRepo, push_payload

SECRET = "webhook-test-secret"
NEW_CODE = {"main.py": FASTAPI_FILES["main.py"] + "# faster\n"}


@pytest.fixture
def world(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[World]:
    monkeypatch.setattr(settings, "github_webhook_secret", SECRET)
    made = build_world(client, db_session, fake_github, monkeypatch)
    FakeWorkspace.remembers = True
    made.release()
    yield made
    FakeWorkspace.reset()


def remote(world: World) -> FakeRepo:
    [repo] = world.github.repos.values()
    return repo


def rule(world: World, status: int = 200, **values: Any) -> Any:
    body = {"on_push": True, "branch": "main", "wait_for_checks": False} | values
    response = world.client.put(
        f"/environments/{world.environment.id}/delivery", json=body, headers=world.h
    )
    assert response.status_code == status, response.text
    return response.json()


def push(world: World, files: dict[str, str] | None = None, branch: str = "main") -> str:
    history = remote(world).commits.get(branch, [])
    sha = remote(world).add_commit(branch, f"change {len(history)}", files or NEW_CODE)
    body = push_payload(remote(world), branch, [sha])
    signature = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    headers = {"X-GitHub-Event": "push", "X-Hub-Signature-256": signature}
    assert world.client.post("/webhooks/github", content=body, headers=headers).status_code == 202
    return sha


def overview(world: World) -> Any:
    return world.get(f"/environments/{world.environment.id}/delivery")


def newest(world: World) -> Any:
    return overview(world)["recent"][0]


def step(world: World) -> None:
    """One round of both processes, with nothing left waiting for its time."""
    db = world.db
    db.execute(update(Delivery).values(next_at=now() - timedelta(seconds=1)))
    db.commit()
    worker_side.advance(db, world.github.client())
    queued = db.scalar(
        select(RepositoryAnalysis.id).where(RepositoryAnalysis.status == "QUEUED").limit(1)
    )
    if queued is not None:
        run_queued_job_inline(db, world.github, queued)
    runner_side.start_next(db)
    status = db.scalar(select(Deployment.status).order_by(Deployment.created_at.desc()).limit(1))
    for table in (jobs.WORKER_JOBS, jobs.RUNNER_JOBS):
        if status in table:
            world.run(table[status][0])


def settle(world: World) -> Any:
    """Until the newest delivery ended or its plan waits for a person."""
    for _ in range(20):
        latest = newest(world)
        if latest["terminal"] or latest["deployment_status"] == "AWAITING_APPROVAL":
            return latest
        step(world)
    raise AssertionError(f"it never ends: {newest(world)}")


# ───────────────────────── off until somebody turns it on ─────────────────────────
def test_a_push_does_nothing_by_default(world: World) -> None:
    assert overview(world)["rule"]["on_push"] is False
    push(world)
    assert overview(world)["recent"] == []


def test_a_rule_is_an_admins_and_leaves_a_trace(world: World) -> None:
    path = f"/environments/{world.environment.id}/delivery"
    member = make_user(world.db, "Member")
    world.db.add(TeamMember(team_id=world.team.id, user_id=member.id, role="DEVELOPER"))
    world.db.commit()
    body = {"on_push": True, "branch": "main"}
    refused = world.client.put(path, json=body, headers=headers_for(member))
    assert refused.status_code == 403
    assert world.client.get(path, headers=headers_for(member)).status_code == 200
    stranger = headers_for(make_user(world.db, "Stranger"))
    assert world.client.get(path, headers=stranger).status_code == 404

    saved = rule(world, approval="new_versions")
    assert saved["approved_by"] == world.owner.name
    assert (saved["repository"], saved["branches"]) == ("acme/" + remote(world).name, ["main"])
    entry = world.db.scalar(select(AuditLog).where(AuditLog.action == "DELIVERY_RULE_CHANGED"))
    assert entry is not None
    assert entry.details["changed"]["approval"] == "new_versions"
    assert rule(world, approval="always")["approved_by"] is None


def test_a_rule_needs_a_branch(world: World) -> None:
    rule(world, 422, branch=None)
    rule(world, 422, required_checks=[" "])
    rule(world, 422, approval="never")


# ───────────────────────── a push ─────────────────────────
def test_a_push_becomes_a_plan_that_waits_for_a_person(world: World) -> None:
    rule(world)
    sha = push(world)
    found = settle(world)
    assert (found["commit_sha"], found["automatic"]) == (sha, True)
    deployment = world.get(f"/deployments/{found['deployment_id']}")
    assert (deployment["trigger_type"], deployment["commit_sha"]) == ("AUTO", sha)
    waits = next(s for s in deployment["steps"] if s["step_type"] == "APPROVAL")
    assert "every time" in waits["output_data"]["needs_a_person"]
    # the design a person approved serves the new code
    [first, second] = world.db.scalars(select(Deployment).order_by(Deployment.created_at)).all()
    assert first.architecture_version_id == second.architecture_version_id
    assert first.analysis_id != second.analysis_id

    world.approve(deployment["id"])
    assert settle(world)["status"] == "SUCCESS"


def test_new_versions_can_go_by_themselves(world: World) -> None:
    rule(world, approval="new_versions")
    push(world)
    found = settle(world)
    assert found["status"] == "SUCCESS"
    approval = world.db.scalar(select(Approval).order_by(Approval.decided_at.desc()).limit(1))
    assert approval is not None
    assert approval.approved_by == world.owner.id
    assert "Allowed in advance for dev" in (approval.reason or "")
    assert approval.consumed_at is not None
    actions = [e["action"] for e in world.get(f"/deployments/{found['deployment_id']}/audit")]
    assert "DEPLOYMENT_APPROVED" in actions


@pytest.mark.parametrize("approval", ["new_versions", "within_rules"])
def test_more_than_the_rule_says_waits_for_a_person(world: World, approval: str) -> None:
    rule(world, approval=approval)
    FakeWorkspace.also_changes = {"aws_db_instance.this": ["update"]}
    if approval == "within_rules":
        FakeWorkspace.also_changes = {"aws_lb.this": ["delete", "create"]}
    push(world)
    found = settle(world)
    assert found["deployment_status"] == "AWAITING_APPROVAL"
    steps = world.get(f"/deployments/{found['deployment_id']}")["steps"]
    reason = next(s["output_data"] for s in steps if s["step_type"] == "APPROVAL")
    assert reason["needs_a_person"].startswith("The plan")


def test_other_changes_can_go_within_the_rules(world: World) -> None:
    rule(world, approval="within_rules")
    FakeWorkspace.also_changes = {"aws_db_instance.this": ["update"]}
    push(world)
    assert settle(world)["status"] == "SUCCESS"


def test_settings_somebody_changed_meanwhile_are_not_a_new_version(world: World) -> None:
    rule(world, approval="new_versions")
    size = {"settings": {"memory": 1024}}
    path = f"/environments/{world.environment.id}"
    assert world.client.patch(path, json=size, headers=world.h).status_code == 200
    push(world)
    assert settle(world)["deployment_status"] == "AWAITING_APPROVAL"


def test_a_part_the_code_needs_now_is_a_persons_decision(world: World) -> None:
    rule(world, approval="within_rules")
    more = FASTAPI_FILES["requirements.txt"] + "redis==5.0.8\n"
    push(world, {"requirements.txt": more})
    found = settle(world)
    assert found["deployment_status"] == "AWAITING_APPROVAL"
    deployment = world.get(f"/deployments/{found['deployment_id']}")
    reason = next(s["output_data"] for s in deployment["steps"] if s["step_type"] == "APPROVAL")
    assert reason["needs_a_person"] == "The new code adds cache."
    assert FakeWorkspace.made[-1].variables["cache"] is not None
    version = world.db.scalar(select(Deployment).order_by(Deployment.created_at.desc()).limit(1))
    assert version is not None
    assert str(version.architecture_version_id) != world.version_id


def test_a_permission_ends_with_the_role_of_who_gave_it(world: World) -> None:
    rule(world, approval="new_versions")
    world.db.execute(
        update(TeamMember).where(TeamMember.user_id == world.owner.id).values(role="DEVELOPER")
    )
    push(world)
    assert settle(world)["deployment_status"] == "AWAITING_APPROVAL"


def test_a_permission_in_advance_needs_the_second_factor_too(world: World) -> None:
    rule(world, approval="new_versions")
    world.environment.second_factor = True
    world.db.commit()
    push(world)
    assert settle(world)["deployment_status"] == "AWAITING_APPROVAL"
    world.owner.second_factor = True
    world.db.commit()
    push(world, {"app/more.py": "x = 1\n"})
    assert settle(world)["status"] == "SUCCESS"


def test_a_plan_that_breaks_a_rule_is_never_applied(world: World) -> None:
    rule(world, approval="within_rules")
    FakeWorkspace.break_rule = True
    FakeWorkspace.also_changes = {"aws_lb.this": ["update"]}
    push(world)
    found = settle(world)
    assert (found["status"], found["deployment_status"]) == ("FAILED", "BLOCKED")


# ───────────────────────── the repository's own checks ─────────────────────────
def test_code_waits_for_the_checks_of_the_repository(world: World) -> None:
    rule(world, wait_for_checks=True)
    remote(world).check_runs = {"tests": ("in_progress", None), "lint": ("completed", "success")}
    push(world)
    step(world)
    found = newest(world)
    assert (found["status"], found["reason"]) == ("CHECKING", "Waits for tests.")
    remote(world).check_runs["tests"] = ("completed", "skipped")
    remote(world).statuses = {"ci/other": "success"}
    assert settle(world)["deployment_status"] == "AWAITING_APPROVAL"


def test_code_that_fails_its_checks_is_not_deployed(world: World) -> None:
    rule(world, wait_for_checks=True)
    remote(world).check_runs = {"tests": ("completed", "failure")}
    push(world)
    found = settle(world)
    assert found["status"] == "FAILED"
    assert "tests did not pass" in found["reason"]
    assert found["deployment_id"] is None


def test_only_the_checks_the_rule_names_count(world: World) -> None:
    rule(world, wait_for_checks=True, required_checks=["tests"])
    remote(world).check_runs = {"docs": ("completed", "failure")}
    push(world)
    step(world)
    assert newest(world)["reason"] == "Waits for tests."  # it has not even started
    world.db.execute(update(Delivery).values(created_at=now() - timedelta(hours=3)))
    found = settle(world)
    assert (found["status"], "within two hours" in found["reason"]) == ("FAILED", True)


def test_a_repository_without_checks_is_given_a_moment(world: World) -> None:
    rule(world, wait_for_checks=True)
    push(world)
    step(world)
    assert newest(world)["status"] == "CHECKING"
    world.db.execute(update(Delivery).values(created_at=now() - timedelta(minutes=2)))
    step(world)
    assert newest(world)["status"] != "CHECKING"


def test_a_busy_github_is_asked_again(world: World) -> None:
    rule(world, wait_for_checks=True)
    push(world)
    world.github.rate_limited = True
    step(world)
    found = newest(world)
    assert (found["status"], "rate limit" in found["reason"]) == ("CHECKING", True)
    world.db.execute(update(Delivery).values(created_at=now() - timedelta(hours=3)))
    step(world)
    assert newest(world)["status"] == "FAILED"


# ───────────────────────── several pushes ─────────────────────────
def test_the_newest_commit_wins(world: World) -> None:
    rule(world)
    push(world)
    settle(world)  # its plan waits
    last = push(world, {"main.py": "app = 2\n" + FASTAPI_FILES["main.py"]})
    found = settle(world)
    assert found["commit_sha"] == last
    step(world)
    [current, older] = overview(world)["recent"]
    assert (current["deployment_status"], older["status"]) == ("AWAITING_APPROVAL", "SUPERSEDED")


def test_a_commit_that_did_not_start_yet_gives_way(world: World) -> None:
    rule(world)
    push(world)
    push(world, {"main.py": "app = 2\n" + FASTAPI_FILES["main.py"]})
    states = [d["status"] for d in overview(world)["recent"]]
    assert states == ["CHECKING", "SUPERSEDED"]
    rule(world, on_push=False)
    assert newest(world)["status"] == "SUPERSEDED"


def test_a_push_waits_while_the_environment_changes(world: World) -> None:
    rule(world)
    created = world.deploy()
    push(world)
    for _ in range(3):
        db = world.db
        db.execute(update(Delivery).values(next_at=now()))
        worker_side.advance(db, world.github.client())
        if queued := db.scalar(
            select(RepositoryAnalysis.id).where(RepositoryAnalysis.status == "QUEUED")
        ):
            run_queued_job_inline(db, world.github, queued)
    runner_side.start_next(world.db)
    assert "changing this environment" in newest(world)["reason"]
    world.run("plan")
    assert settle(world)["deployment_status"] == "AWAITING_APPROVAL"
    assert world.get(f"/deployments/{created['id']}")["error_code"] == "SUPERSEDED"


def test_another_branch_or_project_is_not_followed(world: World) -> None:
    rule(world, branch="release")
    push(world)
    assert overview(world)["recent"] == []
    push(world, branch="release")  # a branch CloudPilot had not seen
    assert newest(world)["branch"] == "release"


# ───────────────────────── what stops new code ─────────────────────────
def test_a_new_variable_without_a_value_is_named(world: World) -> None:
    rule(world, approval="within_rules")
    code = "import os\nKEY = os.environ['STRIPE_KEY']\n" + FASTAPI_FILES["main.py"]
    push(world, {"main.py": code})
    found = settle(world)
    assert found["status"] == "BLOCKED"
    assert "STRIPE_KEY" in found["reason"]


def test_a_question_goes_to_a_person(world: World) -> None:
    rule(world)
    push(world, {"admin/Dockerfile": "FROM python:3.12\n", "admin/app.py": "print(1)\n"})
    history = remote(world).files[remote(world).commits["main"][0]["sha"]]
    for name in FASTAPI_FILES:
        history.pop(name)
    found = settle(world)
    assert found["status"] == "BLOCKED"
    assert found["analysis_id"]
    assert found["reason"]


def test_code_cloudpilot_cannot_deploy_says_why(world: World) -> None:
    rule(world)
    more = FASTAPI_FILES["requirements.txt"] + "elasticsearch==8.15.0\n"
    push(world, {"requirements.txt": more})
    found = settle(world)
    assert found["status"] == "BLOCKED"
    assert found["reason"]


def test_nothing_is_followed_before_the_first_deployment(world: World) -> None:
    world.environment.delivery = {}
    other = Environment(
        project_id=world.project.id,
        aws_account_id=world.account.id,
        name="prod",
        size="production",
        settings={},
        delivery={"on_push": True, "branch": "main"},
    )
    world.db.add(other)
    world.db.commit()
    push(world)
    assert world.get(f"/environments/{other.id}/delivery")["recent"] == []
    refused = world.client.post(f"/environments/{other.id}/deliveries", headers=world.h)
    assert refused.status_code == 400
    assert "Nothing runs in prod yet" in refused.json()["error"]["message"]


# ───────────────────────── the way back ─────────────────────────
def unhealthy(monkeypatch: pytest.MonkeyPatch) -> None:
    broken = verify.HealthResult(False, "https://d111.cloudfront.net/health", 30, 502, None)
    monkeypatch.setattr(verify, "http_health", lambda url, **_: broken)


def test_a_release_that_does_not_answer_goes_back(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    good = FakeWorkspace.applied
    rule(world, approval="new_versions", undo_failed=True)
    with monkeypatch.context() as patch:
        unhealthy(patch)
        push(world)
        settle(world)
    found = newest(world)
    assert found["status"] == "FAILED"
    assert "going back to the release before" in found["reason"]
    for _ in range(3):
        step(world)
    last = world.get(f"/projects/{world.project.id}/deployments")[0]
    assert last["status"] == "SUCCESS"
    assert world.get(f"/deployments/{last['id']}")["trigger_type"] == "AUTO"
    assert FakeWorkspace.applied == good


def test_going_back_is_off_unless_asked_for(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    rule(world, approval="new_versions")
    unhealthy(monkeypatch)
    push(world)
    found = settle(world)
    assert (found["status"], found["deployment_status"]) == ("FAILED", "FAILED")
    assert "answered HTTP 502" in found["reason"]
    assert world.db.scalar(select(func.count()).select_from(Deployment)) == 2


def test_a_way_back_that_does_not_exist_is_said(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    rule(world, approval="new_versions", undo_failed=True)
    unhealthy(monkeypatch)
    push(world)
    for _ in range(20):
        if newest(world)["deployment_status"] == "FAILED":
            break
        step(world)
    first = world.db.scalar(select(Deployment).order_by(Deployment.created_at).limit(1))
    assert first is not None
    first.status = "DESTROYED"
    world.db.commit()
    found = settle(world)
    assert found["status"] == "FAILED"
    assert "Going back was not possible" in found["reason"]


def test_an_account_that_does_not_answer_is_asked_again(world: World) -> None:
    rule(world, approval="new_versions")
    push(world)
    world.aws.fail["ecr:DescribeImages"] = "ServerException"
    for _ in range(4):
        step(world)
    found = newest(world)
    assert (found["status"], found["reason"]) == (
        "READY",
        "AWS did not answer about earlier builds.",
    )
    world.aws.fail.clear()
    assert settle(world)["status"] == "SUCCESS"


def test_an_environment_that_is_gone_gets_no_new_code(world: World) -> None:
    rule(world)
    push(world)
    step(world)
    world.environment.archived_at = now()
    world.db.commit()
    for _ in range(4):
        step(world)
    delivery = world.db.scalar(select(Delivery))
    assert delivery is not None
    assert (delivery.status, delivery.reason) == ("BLOCKED", "The environment was removed.")


# ───────────────────────── by hand, and without a webhook ─────────────────────────
def test_a_person_can_ask_for_the_newest_code(world: World) -> None:
    sha = remote(world).add_commit("main", "without a webhook", NEW_CODE)
    address = f"/environments/{world.environment.id}/deliveries"
    answer = world.post(address, status=202)
    assert (answer["commit_sha"], answer["automatic"]) == (sha, False)
    assert world.get(f"/deliveries/{answer['id']}") == newest(world)
    missing = world.client.get(f"/deliveries/{uuid.uuid4()}", headers=world.h)
    assert missing.status_code == 404
    world.db.execute(update(Delivery).values(created_at=now() - timedelta(minutes=2)))
    assert settle(world)["deployment_status"] == "AWAITING_APPROVAL"


def test_a_pipeline_names_the_commit_it_tested(world: World) -> None:
    address = f"/environments/{world.environment.id}/deliveries"
    tested = remote(world).add_commit("main", "tested", NEW_CODE)
    remote(world).add_commit("main", "not tested yet", NEW_CODE | {"new.py": "x = 1"})
    assert world.post(address, {"commit_sha": tested}, 202)["commit_sha"] == tested
    # GitHub finds commits of forks and other branches too
    elsewhere = remote(world).add_commit("feature", "somebody else's", NEW_CODE)
    refused = world.post(address, {"commit_sha": elsewhere}, 400)
    assert "is not on the branch 'main'" in refused["error"]["message"]
    world.post(address, {"commit_sha": "main"}, 422)


def test_branches_are_looked_at_when_nobody_tells(world: World) -> None:
    db, github = world.db, world.github.client()
    assert worker_side.look_at_branches(db, github) == 0  # nothing to follow
    rule(world)
    assert overview(world)["has_webhook"] is False
    assert worker_side.look_at_branches(db, github) == 1
    assert overview(world)["recent"] == []  # what runs is the newest already
    sha = remote(world).add_commit("main", "pushed", NEW_CODE)
    assert worker_side.look_at_branches(db, github) == 0  # not every time
    db.execute(update(Environment).values(branch_checked_at=now() - timedelta(minutes=6)))
    assert worker_side.look_at_branches(db, github) == 1
    assert newest(world)["commit_sha"] == sha
    db.execute(update(Environment).values(branch_checked_at=None))
    db.execute(update(Repository).values(access_mode="GITHUB_APP"))
    assert worker_side.look_at_branches(db, github) == 0
    assert overview(world)["has_webhook"] is True


# ───────────────────────── on GitHub ─────────────────────────
@pytest.fixture
def app_key(monkeypatch: pytest.MonkeyPatch, world: World) -> None:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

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
    world.db.commit()


@pytest.mark.usefixtures("app_key")
def test_github_shows_the_deployment(world: World) -> None:
    rule(world, approval="new_versions")
    sha = push(world)
    found = settle(world)
    assert found["status"] == "SUCCESS", found["reason"]
    [shown] = remote(world).deployments
    assert (shown["ref"], shown["environment"], shown["required_contexts"]) == (sha, "dev", [])
    states = remote(world).deployment_states
    assert [s["state"] for s in states] == ["in_progress", "success"]
    assert states[-1]["environment_url"] == "https://d111.cloudfront.net"
    assert f"/projects/{world.project.id}/deployments/" in states[-1]["log_url"]


@pytest.mark.usefixtures("app_key")
def test_a_delivery_goes_on_where_github_refuses_to_show_it(world: World) -> None:
    remote(world).app_may_write = False
    rule(world, approval="new_versions")
    push(world)
    assert settle(world)["status"] == "SUCCESS"
    writes = [r for r in world.github.requests if r.url.path.endswith("/deployments")]
    assert len(writes) == 1
