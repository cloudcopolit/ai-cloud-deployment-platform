"""A deployment as a customer sees it: build, plan, hash-bound approval, apply, rollout, health,
promotion, rollback and destroy, with every refusal on the way (ADR-029..041). AWS is
tests/fake_aws.py, which also refuses calls the onboarding stack does not permit."""

from __future__ import annotations

import io
import tarfile
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import settings
from app.deploy import jobs, release, verify
from app.models import (
    Approval,
    ArchitectureVersion,
    AuditLog,
    Deployment,
    DeploymentStep,
    EnvironmentVariable,
    InfrastructureResource,
    Repository,
    RepositoryAnalysis,
    TeamMember,
)
from tests.deploy_world import PLATFORM, FakeWorkspace, World, build_world
from tests.factories import (
    headers_for,
    make_account,
    make_environment,
    make_user,
    run_queued_job_inline,
)
from tests.fake_aws import ACCOUNT
from tests.fakes import FakeGitHub

REGISTRY = f"{ACCOUNT}.dkr.ecr.eu-west-1.amazonaws.com"
IMAGE = f"{REGISTRY}/mine@sha256:" + "a" * 64


@pytest.fixture
def world(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> World:
    return build_world(client, db_session, fake_github, monkeypatch)


def steps(deployment: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {s["step_type"]: s for s in deployment["steps"]}


def image(deployment: dict[str, Any]) -> str:
    """Image of a release with one service."""
    [service] = deployment["services"]
    return str(service["image_uri"])


def release_with(deployment: Deployment, command: str) -> None:
    [name] = deployment.config["variables"]["services"]
    commands = [{"service": name, "command": command}]
    deployment.config = {**deployment.config, "release_commands": commands}


def statuses(deployment: dict[str, Any]) -> dict[str, str]:
    return {name: step["status"] for name, step in steps(deployment).items()}


# ───────────────────────── the whole way ─────────────────────────
def test_a_release_from_the_repository_to_a_healthy_address(world: World) -> None:
    created = world.deploy()
    assert created["status"] == "SOURCE_QUEUED"
    assert created["environment"]["name"] == "dev"
    assert created["kind"] == "release"
    assert created["access"] == "private"
    assert created["allowed_cidrs"] == [PLATFORM, "203.0.113.7/32"]  # CloudPilot's check gets in
    assert created["url"] is None

    assert world.run("source") == "QUEUED"
    ((url, archive),) = world.uploads.items()
    assert f"builds/{created['id']}/source.tar.gz" in url
    with tarfile.open(fileobj=io.BytesIO(archive)) as packed:
        assert "main.py" in packed.getnames()  # without GitHub's wrapper folder

    assert world.run("plan") == "AWAITING_APPROVAL"
    planned = world.get(f"/deployments/{created['id']}")
    assert planned["terminal"] is True
    assert image(planned).startswith(f"{REGISTRY}/cloudpilot/")
    assert "@sha256:" in image(planned)
    assert steps(planned)["BUILD"]["output_data"]["reused"] == []
    assert all(c["passed"] for c in planned["policy_results"]), planned["policy_results"]
    assert planned["cost_estimate"]["monthly_total"] > 0
    assert planned["cost_estimate"]["monthly_change"] == planned["cost_estimate"]["monthly_total"]
    build = next(iter(world.aws.builds.values()))["values"]
    assert build["SOURCE_SHA256"] == steps(planned)["SOURCE"]["output_data"]["sha256"]
    assert world.aws.called("s3:DeleteObject")  # the source does not stay in the bucket

    applying = world.approve(created["id"])
    assert applying["status"] == "APPLY_QUEUED"
    assert world.run("apply") == "VERIFY_QUEUED"
    assert world.run("verify") == "SUCCESS"

    done = world.get(f"/deployments/{created['id']}")
    assert done["url"] == "https://d111.cloudfront.net"
    assert done["health"]["passed"] is True
    assert statuses(done) == {
        "SOURCE": "SUCCESS",
        "BUILD": "SUCCESS",
        "PLAN": "SUCCESS",
        "POLICY_CHECK": "SUCCESS",
        "APPROVAL": "SUCCESS",
        "APPLY": "SUCCESS",
        "RELEASE": "SKIPPED",
        "ROLLOUT": "SUCCESS",
        "HEALTH_CHECK": "SUCCESS",
        "DESTROY": "QUEUED",
        "VERIFY_CLEAN": "QUEUED",
    }
    assert [r["resource_type"] for r in done["resources"]] == ["aws_vpc"]
    environment = world.get(f"/environments/{world.environment.id}")
    assert environment["url"] == "https://d111.cloudfront.net"
    assert environment["live_deployment_id"] == created["id"]
    assert environment["pending_settings"] == []

    log = [e["action"] for e in world.get(f"/deployments/{created['id']}/audit")]
    assert log == [
        "DEPLOYMENT_REQUESTED",
        "BUILT",
        "PLAN_CREATED",
        "DEPLOYMENT_APPROVED",
        "APPLY_REQUESTED",
        "APPLY_STARTED",
        "APPLY_SUCCEEDED",
        "DEPLOYMENT_SUCCEEDED",
    ]
    assert audit.verify_chain(world.db, world.team.id)


def test_the_upload_address_is_used_once_and_never_shown(world: World) -> None:
    created = world.deploy()
    assert "signature" not in str(created)
    step = world.db.scalar(
        select(DeploymentStep).where(
            DeploymentStep.deployment_id == uuid.UUID(created["id"]),
            DeploymentStep.step_type == "SOURCE",
        )
    )
    assert step is not None
    assert "signature" in step.input_data["upload_url"]  # type: ignore[index]
    world.run("source")
    world.db.refresh(step)
    assert step.input_data is None


def test_the_second_release_of_a_commit_reuses_its_image(world: World) -> None:
    first = world.release()
    second = world.deploy()
    assert second["status"] == "QUEUED"
    assert image(second) == image(first)
    assert statuses(second)["SOURCE"] == statuses(second)["BUILD"] == "SKIPPED"
    assert len(world.aws.builds) == 1


def test_the_release_command_runs_before_the_rollout(world: World) -> None:
    created = world.deploy(source={"type": "image", "image_uri": IMAGE})
    deployment = world.db.get(Deployment, uuid.UUID(created["id"]))
    assert deployment is not None
    release_with(deployment, "alembic upgrade head")
    world.db.commit()
    world.run("plan")
    world.approve(created["id"])
    world.run("apply")
    order = [name for name, _ in world.aws.calls if name in {"ecs:RunTask", "ecs:UpdateService"}]
    # the second one only says how the next release goes
    assert order == ["ecs:RunTask", "ecs:UpdateService", "ecs:UpdateService"]
    release = steps(world.get(f"/deployments/{created['id']}"))["RELEASE"]
    assert release["output_data"]["command"] == "alembic upgrade head"


def test_variables_reach_the_stack_and_secret_values_do_not(world: World) -> None:
    world.client.put(
        f"/environments/{world.environment.id}/variables",
        json={
            "set": [
                {"name": "LOG_LEVEL", "kind": "plain", "value": "info"},
                {"name": "JWT_SECRET", "kind": "secret", "value": "very-secret-value"},
            ]
        },
        headers=world.h,
    ).raise_for_status()
    done = world.release()
    stack = FakeWorkspace.made[-1].variables
    assert stack["environment"] == {"LOG_LEVEL": "info"}
    assert stack["app_secret"]["names"] == ["JWT_SECRET"]
    assert "very-secret-value" not in str(stack)
    assert "very-secret-value" not in str(done)
    ((_, secret),) = world.aws.secrets.items()
    assert secret["labels"]["cloudpilot-live"] == stack["app_secret"]["version_id"]


# ───────────────────────── requests that cannot work ─────────────────────────
def test_everything_missing_is_said_at_once(world: World) -> None:
    empty = make_environment(world.db, world.project, None, name="empty", settings={})
    response = world.deploy(400, environment_id=str(empty.id))
    codes = [d["code"] for d in response["error"]["details"]]
    assert codes == ["NO_PLACE", "NO_ALLOWED_ADDRESSES"]


def test_missing_variables_stop_a_deployment_until_a_person_decides(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    files = {
        "requirements.txt": "fastapi==0.115.0\nuvicorn==0.32.0\npsycopg==3.2.3\n",
        "main.py": 'import os\nfrom fastapi import FastAPI\nKEY = os.environ["PAYMENTS_KEY"]\n'
        'DB = os.environ["DATABASE_URL"]\napp = FastAPI()\n@app.get("/health")\ndef h():\n'
        "    return {}\n",
        "Dockerfile": 'FROM python:3.12-slim\nEXPOSE 8000\nCMD ["uvicorn", "main:app"]\n',
    }
    world = build_world(client, db_session, fake_github, monkeypatch, files)
    response = world.deploy(400)
    assert [d["code"] for d in response["error"]["details"]] == ["MISSING_VARIABLES"]
    assert "PAYMENTS_KEY" in response["error"]["message"]
    assert "DATABASE_URL" not in response["error"]["message"]  # CloudPilot provides it
    assert world.deploy(allow_missing_variables=True)["status"] == "SOURCE_QUEUED"


def test_a_plan_the_stack_cannot_hold_is_refused(world: World) -> None:
    row = world.db.get(ArchitectureVersion, uuid.UUID(world.version_id))
    assert row is not None
    plan = dict(row.architecture_data)
    queue = {"id": "queue", "type": "sqs", "config": {}, "rationale": "jobs"}
    row.architecture_data = {**plan, "components": [*plan["components"], queue]}
    world.db.commit()
    assert "sqs" in world.deploy(400)["error"]["message"]
    row.architecture_data = {**plan, "archetype": None, "automated": False}
    world.db.commit()
    assert world.deploy(400)["error"]["details"][0]["code"] == "NOT_AUTOMATED"


@pytest.mark.parametrize(
    ("status", "region", "code"),
    [
        ("PENDING_VERIFICATION", "eu-west-1", "AWS_ACCOUNT_NOT_ACTIVE"),
        ("ACTIVE", "sa-east-1", "REGION_NOT_SUPPORTED"),
    ],
)
def test_the_account_must_be_verified_and_priced(
    world: World, status: str, region: str, code: str
) -> None:
    world.account.status, world.account.default_region = status, region
    world.db.commit()
    assert world.deploy(400)["error"]["details"][0]["code"] == code


def test_an_image_must_be_pinned_and_in_the_same_registry(world: World) -> None:
    elsewhere = "docker.io/library/nginx@sha256:" + "b" * 64
    refused = world.deploy(400, source={"type": "image", "image_uri": elsewhere})
    assert "own registry" in refused["error"]["message"]
    world.deploy(422, source={"type": "image", "image_uri": f"{REGISTRY}/mine:latest"})


def test_deployments_need_cloudpilots_own_identity(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import settings

    monkeypatch.setattr(settings, "cloudpilot_aws_access_key_id", None)
    assert "disabled" in world.deploy(503)["error"]["message"]


def test_aws_refusing_the_role_is_an_upstream_error(world: World) -> None:
    world.aws.fail["sts:AssumeRole"] = "AccessDenied"
    assert "verify the connection" in world.deploy(502)["error"]["message"]
    world.aws.fail = {"ecr:DescribeImages": "ServerException"}
    assert "earlier builds" in world.deploy(502)["error"]["message"]
    assert world.db.scalar(select(Deployment)) is None


# ───────────────────────── who may do what ─────────────────────────
def test_viewers_look_and_strangers_see_nothing(world: World) -> None:
    member, stranger = make_user(world.db), make_user(world.db)
    world.db.add(TeamMember(team_id=world.team.id, user_id=member.id, role="VIEWER"))
    world.db.commit()
    created = world.deploy(source={"type": "image", "image_uri": IMAGE})
    path = f"/deployments/{created['id']}"
    body = {
        "environment_id": str(world.environment.id),
        "architecture_version_id": world.version_id,
    }
    reads = [path, f"{path}/audit", f"/projects/{world.project.id}/deployments"]
    writes: list[tuple[str, dict[str, Any]]] = [
        (f"/projects/{world.project.id}/deployments", body),
        (f"{path}/approve", {"decision": "APPROVED", "plan_hash": "0" * 64}),
        (f"{path}/apply", {}),
        (f"{path}/cancel", {}),
        (f"{path}/promote", {"environment_id": str(world.environment.id)}),
        (f"/environments/{world.environment.id}/rollback", {}),
        (f"/environments/{world.environment.id}/destroy", {"confirm": "dev"}),
    ]
    for user, read_status, write_status in ((member, 200, 403), (stranger, 404, 404)):
        h = headers_for(user)
        assert {world.client.get(p, headers=h).status_code for p in reads} == {read_status}
        assert {world.client.post(p, json=b, headers=h).status_code for p, b in writes} == {
            write_status
        }


def test_parts_of_another_project_are_invisible(world: World) -> None:
    other_team = build_other_project(world)
    assert world.deploy(404, environment_id=str(other_team))["error"]["code"] == "NOT_FOUND"
    assert world.deploy(404, architecture_version_id=str(uuid.uuid4()))
    unknown = world.client.get(f"/deployments/{uuid.uuid4()}", headers=world.h)
    assert unknown.status_code == 404


def build_other_project(world: World) -> uuid.UUID:
    from tests.factories import make_project

    project = make_project(world.db, world.team)
    return make_environment(world.db, project, world.account).id


# ───────────────────────── one at a time ─────────────────────────
def test_a_running_deployment_blocks_the_next_one(world: World) -> None:
    first = world.deploy()
    second = world.deploy(409)
    assert second["error"]["details"]["deployment_id"] == first["id"]


def test_a_newer_deployment_replaces_a_plan_that_waits(world: World) -> None:
    first = world.deploy()
    world.run("source")
    world.run("plan")
    second = world.deploy()
    replaced = world.get(f"/deployments/{first['id']}")
    assert (replaced["status"], replaced["error_code"]) == ("CANCELLED", "SUPERSEDED")
    assert second["status"] == "QUEUED"  # the image is there already


def test_cancel_before_anything_happens(world: World) -> None:
    created = world.deploy()
    cancelled = world.post(f"/deployments/{created['id']}/cancel")
    assert cancelled["status"] == "CANCELLED"
    assert set(statuses(cancelled).values()) == {"SKIPPED"}
    assert (
        "Too late"
        in world.post(f"/deployments/{created['id']}/cancel", status=409)["error"]["message"]
    )
    assert jobs.claim(world.db, "w", jobs.WORKER_JOBS) is None


# ───────────────────────── approval ─────────────────────────
def planned(world: World) -> dict[str, Any]:
    created = world.deploy(source={"type": "image", "image_uri": IMAGE})
    assert world.run("plan") == "AWAITING_APPROVAL"
    result: dict[str, Any] = world.get(f"/deployments/{created['id']}")
    return result


def test_apply_needs_an_approval_of_exactly_this_plan(world: World) -> None:
    deployment = planned(world)
    path = f"/deployments/{deployment['id']}"
    world.post(f"{path}/apply", status=403)
    wrong = {"decision": "APPROVED", "plan_hash": "0" * 64}
    assert "changed" in world.post(f"{path}/approve", wrong, 409)["error"]["message"]
    refused = world.db.scalars(
        select(AuditLog.action).where(AuditLog.target_id == deployment["id"])
    ).all()
    assert "APPROVAL_REFUSED_HASH_MISMATCH" in refused
    right = {"decision": "APPROVED", "plan_hash": deployment["plan_hash"]}
    approval = world.post(f"{path}/approve", right)
    assert approval["expires_at"] is not None
    assert world.post(f"{path}/apply")["status"] == "APPLY_QUEUED"
    world.post(f"{path}/apply", status=409)


def test_a_rejected_plan_ends_there(world: World) -> None:
    deployment = planned(world)
    path = f"/deployments/{deployment['id']}"
    body = {"decision": "REJECTED", "plan_hash": deployment["plan_hash"], "reason": "too big"}
    assert world.post(f"{path}/approve", body)["status"] == "REJECTED"
    after = world.get(path)
    assert (after["status"], after["error_code"]) == ("CANCELLED", "REJECTED")
    assert statuses(after)["APPROVAL"] == "FAILED"
    assert statuses(after)["APPLY"] == "SKIPPED"
    world.post(f"{path}/approve", body, 409)


def test_an_expired_or_foreign_approval_does_not_apply(world: World) -> None:
    deployment = planned(world)
    path = f"/deployments/{deployment['id']}"
    world.post(f"{path}/approve", {"decision": "APPROVED", "plan_hash": deployment["plan_hash"]})
    approval = world.db.scalar(select(Approval))
    assert approval is not None
    approval.plan_hash = "1" * 64
    world.db.commit()
    assert "different plan" in world.post(f"{path}/apply", status=409)["error"]["message"]
    approval.plan_hash, approval.expires_at = (
        deployment["plan_hash"],
        datetime.now(UTC) - timedelta(minutes=1),
    )
    world.db.commit()
    assert "expired" in world.post(f"{path}/apply", status=409)["error"]["message"]
    approval.status = "CONSUMED"
    world.db.commit()
    assert "already used" in world.post(f"{path}/apply", status=409)["error"]["message"]


def test_the_runner_checks_the_approval_again(world: World) -> None:
    deployment = planned(world)
    world.approve(deployment["id"])
    approval = world.db.scalar(select(Approval))
    assert approval is not None
    approval.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    world.db.commit()
    assert world.run("apply") == "FAILED"
    after = world.get(f"/deployments/{deployment['id']}")
    assert after["error_code"] == "APPROVAL_INVALID"
    assert statuses(after)["APPLY"] == "QUEUED"  # nothing reached AWS


def test_a_stored_plan_that_changed_is_not_applied(world: World) -> None:
    deployment = planned(world)
    world.approve(deployment["id"])
    for key in world.aws.objects:
        world.aws.objects[key] += b"tampered"
    assert world.run("apply") == "FAILED"
    assert world.get(f"/deployments/{deployment['id']}")["error_code"] == "PLAN_HASH_MISMATCH"


# ───────────────────────── failures ─────────────────────────
def test_a_build_that_fails_shows_its_log(world: World) -> None:
    created = world.deploy()
    world.run("source")
    world.aws.build_status = "FAILED"
    assert world.run("plan") == "FAILED"
    failed = world.get(f"/deployments/{created['id']}")
    assert failed["error_code"] == "BUILD_FAILED"
    assert steps(failed)["BUILD"]["output_data"]["log_tail"] == ["a line of b"]
    assert statuses(failed)["PLAN"] == "QUEUED"
    assert world.deploy()["status"] == "SOURCE_QUEUED"  # nothing to clean up first


def test_a_plan_that_breaks_a_rule_cannot_be_approved(world: World) -> None:
    FakeWorkspace.break_rule = True
    created = world.deploy(source={"type": "image", "image_uri": IMAGE})
    assert world.run("plan") == "BLOCKED"
    blocked = world.get(f"/deployments/{created['id']}")
    assert [c["id"] for c in blocked["policy_results"] if not c["passed"]] == ["https_only"]
    body = {"decision": "APPROVED", "plan_hash": blocked["plan_hash"]}
    world.post(f"/deployments/{created['id']}/approve", body, 409)


def test_a_plan_over_the_budget_is_blocked(world: World) -> None:
    world.client.patch(
        f"/environments/{world.environment.id}",
        json={"settings": {"monthly_budget_usd": 10}},
        headers=world.h,
    ).raise_for_status()
    created = world.deploy(source={"type": "image", "image_uri": IMAGE})
    assert world.run("plan") == "BLOCKED"
    failed = [
        c for c in world.get(f"/deployments/{created['id']}")["policy_results"] if not c["passed"]
    ]
    assert [c["id"] for c in failed] == ["monthly_budget"]
    assert "the budget is $10.00" in failed[0]["message"]


def test_a_failed_plan_or_apply_says_what_happened(world: World) -> None:
    FakeWorkspace.fail = "plan"
    created = world.deploy(source={"type": "image", "image_uri": IMAGE})
    assert world.run("plan") == "FAILED"
    failed = world.get(f"/deployments/{created['id']}")
    assert steps(failed)["PLAN"]["output_data"]["log_tail"] == ["Error: no such region"]

    FakeWorkspace.fail = None
    deployment = planned(world)
    world.approve(deployment["id"])
    FakeWorkspace.fail = "apply"
    assert world.run("apply") == "FAILED"
    failed = world.get(f"/deployments/{deployment['id']}")
    assert failed["error_code"] == "APPLY_FAILED"
    assert "now has 1 resource." in failed["error_message"]
    assert failed["resources"][0]["status"] == "FAILED"
    assert world.get(f"/environments/{world.environment.id}")["has_infrastructure"] is True


def test_a_release_command_that_fails_keeps_the_old_release(world: World) -> None:
    created = world.deploy(source={"type": "image", "image_uri": IMAGE})
    deployment = world.db.get(Deployment, uuid.UUID(created["id"]))
    assert deployment is not None
    release_with(deployment, "npm run migrate")
    world.db.commit()
    world.run("plan")
    world.approve(created["id"])
    world.aws.command_exit = 3
    assert world.run("apply") == "FAILED"
    failed = world.get(f"/deployments/{created['id']}")
    assert failed["error_code"] == "RELEASE_COMMAND_FAILED"
    assert steps(failed)["RELEASE"]["output_data"]["exit_code"] == 3
    assert "It said: a line of" in failed["error_message"]
    assert "No release is running yet." in failed["error_message"]
    assert not world.aws.called("ecs:UpdateService")


def test_what_a_release_command_needs_runs_once_and_first(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    created = world.deploy(source={"type": "image", "image_uri": IMAGE})
    deployment = world.db.get(Deployment, uuid.UUID(created["id"]))
    assert deployment is not None
    release_with(deployment, "alembic upgrade head")
    world.db.commit()
    world.run("plan")
    world.approve(created["id"])
    skipped: list[Any] = []
    roll_out = release.roll_out
    works = release.RolloutResult(True, False, 0, "", [], ready=("setup",))
    monkeypatch.setattr(release, "get_ready", lambda *_, **__: (works, {"setup"}))

    def noted(*args: Any, **more: Any) -> release.RolloutResult:
        skipped.append(more["skip"])
        return roll_out(*args, **more)

    monkeypatch.setattr(release, "roll_out", noted)
    assert world.run("apply") != "FAILED"
    assert skipped == [["setup"]]
    told = steps(world.get(f"/deployments/{created['id']}"))["RELEASE"]["output_data"]
    assert (told["ready"], told["exit_code"]) == (["setup"], 0)


def test_a_command_whose_database_was_never_made_does_not_run(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    created = world.deploy(source={"type": "image", "image_uri": IMAGE})
    deployment = world.db.get(Deployment, uuid.UUID(created["id"]))
    assert deployment is not None
    release_with(deployment, "alembic upgrade head")
    world.db.commit()
    world.run("plan")
    world.approve(created["id"])
    broken = release.RolloutResult(
        False, False, 0, "setup did not succeed: exit code 2", ["x"], "setup", ("queue",)
    )
    monkeypatch.setattr(release, "get_ready", lambda *_, **__: (broken, set()))
    assert world.run("apply") == "FAILED"
    failed = world.get(f"/deployments/{created['id']}")
    assert failed["error_code"] == "RELEASE_COMMAND_FAILED"
    assert "did not run, because" in failed["error_message"]
    told = steps(failed)["RELEASE"]["output_data"]
    assert (told["failed"], told["ready"]) == ("setup", ["queue"])
    assert not world.aws.called("ecs:RunTask")


def test_a_rollout_that_never_gets_healthy_goes_back(world: World) -> None:
    world.release()
    deployment = planned(world)
    world.approve(deployment["id"])
    world.aws.rollout = "FAILED"
    world.aws.command_exit = 1
    assert world.run("apply") == "FAILED"
    failed = world.get(f"/deployments/{deployment['id']}")
    assert failed["error_code"] == "ROLLOUT_FAILED"
    assert "exit code 1" in failed["error_message"]
    assert "previous release is serving again" in failed["error_message"]
    # whoever draws the application can say which container it was
    rollout = steps(failed)["ROLLOUT"]["output_data"]
    names = {service["name"] for service in failed["services"]}
    assert (rollout["failed"], rollout["rolled_back"]) == (failed["services"][0]["name"], True)
    # names of containers and nothing that AWS or the application said
    assert {rollout["failed"], *rollout["ready"]} <= names
    # the first release still answers visitors
    assert world.get(f"/environments/{world.environment.id}")["url"] is not None


def test_an_address_that_does_not_answer_fails_the_release(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    deployment = planned(world)
    world.approve(deployment["id"])
    world.run("apply")
    sick = verify.HealthResult(False, "https://d111.cloudfront.net/health", 9, 502)
    monkeypatch.setattr(verify, "http_health", lambda url, **_: sick)
    assert world.run("verify") == "FAILED"
    failed = world.get(f"/deployments/{deployment['id']}")
    assert failed["error_code"] == "HEALTH_CHECK_FAILED"
    assert "HTTP 502 after 9 attempts" in failed["error_message"]


def test_a_source_that_cannot_be_fetched_ends_the_deployment(world: World) -> None:
    created = world.deploy()
    world.github.fail_with = 500
    assert world.run("source") == "FAILED"
    assert world.get(f"/deployments/{created['id']}")["error_code"] == "SOURCE_FETCH_FAILED"


def test_an_archive_with_a_dangerous_path_is_refused(world: World) -> None:
    created = world.deploy()
    remote = next(iter(world.github.repos.values()))
    remote.files[created["commit_sha"]]["../../etc/cron.d/x"] = "boom"
    assert world.run("source") == "FAILED"
    assert world.get(f"/deployments/{created['id']}")["error_code"] == "SOURCE_REFUSED"


def test_a_failed_upload_does_not_show_its_address(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    import httpx

    from app.jobs import deployments

    def refuse(url: str, path: object) -> None:
        answer = httpx.Response(307, text="<Error><Code>TemporaryRedirect</Code></Error>")
        raise httpx.HTTPStatusError(url, request=httpx.Request("PUT", url), response=answer)

    monkeypatch.setattr(deployments, "_put", refuse)
    created = world.deploy()
    assert world.run("source") == "FAILED"
    failed = world.get(f"/deployments/{created['id']}")
    assert failed["error_code"] == "SOURCE_UPLOAD_FAILED"
    assert failed["error_message"] == "The upload failed (HTTP 307, TemporaryRedirect)."
    assert "signature" not in str(failed)
    again = world.deploy()
    step = world.db.scalar(
        select(DeploymentStep).where(
            DeploymentStep.deployment_id == uuid.UUID(again["id"]),
            DeploymentStep.step_type == "SOURCE",
        )
    )
    assert step is not None
    step.input_data = None  # an address that was used already
    world.db.commit()
    assert world.run("source") == "FAILED"
    assert world.get(f"/deployments/{again['id']}")["error_code"] == "SOURCE_UNAVAILABLE"


def test_an_error_in_the_worker_is_recorded_too(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(*_: Any, **__: Any) -> Any:
        raise RuntimeError("boom")

    created = world.deploy()
    monkeypatch.setattr(world.github, "client", lambda: explode)
    assert world.run("source") == "FAILED"
    assert world.get(f"/deployments/{created['id']}")["error_code"] == "WORKER_ERROR"


def test_what_will_not_work_is_said_before_the_approval(world: World) -> None:
    created = world.deploy()
    assert created["known_problems"] == []
    analysis = world.db.get_one(RepositoryAnalysis, uuid.UUID(created["analysis_id"]))
    host = {"code": "HARDCODED_HOST", "message": "main.py connects to 'db'.", "severity": "WARNING"}
    other = {"code": "NO_LOCKFILE", "message": "There is none.", "severity": "WARNING"}
    analysis.analysis_data = {**(analysis.analysis_data or {}), "warnings": [host, other]}
    world.db.commit()
    [problem] = world.get(f"/deployments/{created['id']}")["known_problems"]
    assert problem["message"] == "main.py connects to 'db'."


def test_an_unexpected_error_never_leaves_a_deployment_running(world: World) -> None:
    created = world.deploy(source={"type": "image", "image_uri": IMAGE})
    FakeWorkspace.fail = "create"
    assert world.run("plan") == "FAILED"
    ended = world.get(f"/deployments/{created['id']}")
    assert ended["error_code"] == "RUNNER_ERROR"
    states = {step["step_type"]: step["status"] for step in ended["steps"]}
    assert (states["PLAN"], "RUNNING" in states.values()) == ("FAILED", False)


def test_aws_errors_are_explained_by_operation(world: World) -> None:
    created = world.deploy(source={"type": "image", "image_uri": IMAGE})
    world.aws.fail["s3:PutObject"] = "AccessDenied"
    assert world.run("plan") == "FAILED"
    message = world.get(f"/deployments/{created['id']}")["error_message"]
    assert message.startswith("AWS refused UploadFile: AccessDenied")


def test_an_account_that_was_disconnected_stops_the_job(world: World) -> None:
    created = world.deploy(source={"type": "image", "image_uri": IMAGE})
    world.account.status = "VERIFICATION_FAILED"
    world.db.commit()
    assert world.run("plan") == "FAILED"
    assert world.get(f"/deployments/{created['id']}")["error_code"] == "ACCOUNT_NOT_ACTIVE"


def test_a_process_that_disappears_is_noticed(world: World) -> None:
    created = world.deploy()
    deployment = world.db.get(Deployment, uuid.UUID(created["id"]))
    assert deployment is not None
    for status, expected in (("BUILDING", "FAILED"), ("APPLYING", "TIMED_OUT")):
        deployment.status = status
        deployment.heartbeat_at = datetime.now(UTC) - timedelta(hours=1)
        world.db.commit()
        assert jobs.sweep(world.db) == 1
        world.db.refresh(deployment)
        assert (deployment.status, deployment.error_code) == (expected, "RUNNER_LOST")
    assert jobs.sweep(world.db) == 0


def test_only_the_owner_of_a_job_keeps_it_alive(world: World) -> None:
    world.deploy()
    claimed = jobs.claim(world.db, "me", jobs.WORKER_JOBS)
    assert claimed is not None
    assert jobs.heartbeat(world.db, claimed[0], "me") is True
    assert jobs.heartbeat(world.db, claimed[0], "someone else") is False


def test_one_team_has_only_some_of_its_deployments_worked_on_at_once(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = world.deploy()
    other = make_environment(world.db, world.project, world.account, name="second")
    second = world.deploy(environment_id=str(other.id))
    monkeypatch.setattr(settings, "team_deployments_at_once", 1)
    claimed = jobs.claim(world.db, "me", jobs.WORKER_JOBS)
    assert claimed is not None
    assert str(claimed[0]) == first["id"]
    assert jobs.claim(world.db, "me", jobs.WORKER_JOBS) is None
    monkeypatch.setattr(settings, "team_deployments_at_once", 2)
    claimed = jobs.claim(world.db, "me", jobs.WORKER_JOBS)
    assert claimed is not None
    assert str(claimed[0]) == second["id"]


def test_one_runner_keeps_free_for_what_is_short(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A first deployment and a removal wait for AWS for a quarter of an hour. A new version of
    something that runs does not stand behind them."""
    monkeypatch.setattr(settings, "team_deployments_at_once", 1)
    ids = []
    for name in ("one", "two", "three", "four"):
        place = make_environment(world.db, world.project, world.account, name=name)
        ids.append(uuid.UUID(world.deploy(environment_id=str(place.id))["id"]))
    creates, removed, release, plan = (world.db.get_one(Deployment, id_) for id_ in ids)
    creates.status, creates.plan_summary = "APPLY_QUEUED", {"add": 41, "replace": 0, "destroy": 0}
    removed.status = "DESTROY_QUEUED"
    release.status, release.plan_summary = "APPLY_QUEUED", {"add": 1, "replace": 1, "destroy": 0}
    plan.status = "QUEUED"
    world.db.commit()

    def next_job(**short: bool) -> Any:
        return jobs.claim(world.db, "me", jobs.RUNNER_JOBS, **short)

    assert next_job() == (creates.id, "apply")
    assert next_job() is None  # the team has its one
    assert next_job(short_only=True) == (release.id, "apply")
    assert next_job(short_only=True) is None  # and one more, not two
    release.status = "SUCCESS"
    world.db.commit()
    assert next_job(short_only=True) == (plan.id, "plan")
    for done in (creates, plan):
        done.status = "SUCCESS"
    world.db.commit()
    assert next_job(short_only=True) is None  # a removal is never short
    assert next_job() == (removed.id, "destroy")


# ───────────────────────── promotion ─────────────────────────
def production(world: World, **values: Any) -> str:
    environment = make_environment(
        world.db, world.project, world.account, name="prod", size="production", **values
    )
    return str(environment.id)


def test_promotion_brings_the_same_image_to_another_environment(world: World) -> None:
    source = world.release()
    target = production(world)
    promoted = world.post(
        f"/deployments/{source['id']}/promote", {"environment_id": target}, status=201
    )
    assert promoted["kind"] == "promotion"
    assert promoted["promoted_from_id"] == source["id"]
    assert image(promoted) == image(source)
    assert promoted["environment"]["name"] == "prod"
    assert promoted["status"] == "QUEUED"  # with its own plan and its own approval
    world.run("plan")
    stack = FakeWorkspace.made[-1].variables
    [service] = stack["services"].values()
    assert (service["min_tasks"], stack["database"]["multi_az"]) == (2, True)
    assert stack["name_prefix"] != FakeWorkspace.made[0].variables["name_prefix"]


def test_an_image_of_the_customer_is_promoted_as_it_is(world: World) -> None:
    source = world.release(source={"type": "image", "image_uri": IMAGE})
    target = production(world)
    path = f"/deployments/{source['id']}/promote"
    assert image(world.post(path, {"environment_id": target}, status=201)) == IMAGE


def test_only_a_success_is_promoted_and_only_elsewhere(world: World) -> None:
    waiting = planned(world)
    body = {"environment_id": production(world)}
    world.post(f"/deployments/{waiting['id']}/promote", body, status=409)
    done = world.release()
    same = {"environment_id": str(world.environment.id)}
    world.post(f"/deployments/{done['id']}/promote", same, status=400)


# ───────────────────────── rollback ─────────────────────────
def set_plain(world: World, name: str, value: str) -> None:
    world.client.put(
        f"/environments/{world.environment.id}/variables",
        json={"set": [{"name": name, "kind": "plain", "value": value}]},
        headers=world.h,
    ).raise_for_status()


def test_rollback_restores_image_and_variables_on_todays_size(world: World) -> None:
    set_plain(world, "FLAG", "old")
    first = world.release(source={"type": "image", "image_uri": IMAGE})
    set_plain(world, "FLAG", "new")
    newer = IMAGE.replace("a" * 64, "c" * 64)
    second = world.release(source={"type": "image", "image_uri": newer})
    world.client.patch(
        f"/environments/{world.environment.id}",
        json={"settings": {"memory": 1024}},
        headers=world.h,
    ).raise_for_status()

    back = world.post(f"/environments/{world.environment.id}/rollback", status=201)
    assert back["kind"] == "rollback"
    assert back["rollback_target_id"] == first["id"]
    assert back["rolled_back_from_id"] == second["id"]
    assert image(back) == IMAGE
    assert back["services"][0]["release_command"] is None  # migrations are not run backwards
    world.run("plan")
    stack = FakeWorkspace.made[-1].variables
    assert stack["environment"] == {"FLAG": "old"}
    assert [s["memory"] for s in stack["services"].values()] == [1024]
    world.approve(back["id"])
    world.run("apply")
    world.run("verify")
    variables = world.get(f"/environments/{world.environment.id}/variables")
    assert variables["pending"] is True  # today's FLAG is not what runs


def test_rollback_after_a_failed_release_goes_to_the_last_good_one(world: World) -> None:
    good = world.release()
    bad = planned(world)
    world.approve(bad["id"])
    FakeWorkspace.fail = "apply"
    world.run("apply")
    back = world.post(f"/environments/{world.environment.id}/rollback", status=201)
    assert back["rollback_target_id"] == good["id"]


def test_there_must_be_something_to_go_back_to(world: World) -> None:
    path = f"/environments/{world.environment.id}/rollback"
    assert "Nothing is deployed" in world.post(path, status=409)["error"]["message"]
    only = world.release()
    assert "no earlier" in world.post(path, status=409)["error"]["message"]
    world.post(path, {"target_deployment_id": only["id"]}, status=409)


def test_a_release_whose_secrets_are_gone_is_not_rolled_out(world: World) -> None:
    world.client.put(
        f"/environments/{world.environment.id}/variables",
        json={"set": [{"name": "KEY", "kind": "secret", "value": "one"}]},
        headers=world.h,
    ).raise_for_status()
    world.release()
    world.release()
    for secret in world.aws.secrets.values():
        secret["versions"].clear()
    back = world.post(f"/environments/{world.environment.id}/rollback", status=201)
    assert world.run("plan") == "FAILED"
    assert world.get(f"/deployments/{back['id']}")["error_code"] == "SECRET_VERSION_GONE"


# ───────────────────────── destroy ─────────────────────────
def destroy(world: World, status: int = 200) -> Any:
    return world.post(
        f"/environments/{world.environment.id}/destroy",
        {"confirm": world.environment.name},
        status,
    )


def test_destroy_removes_everything_and_proves_it(world: World) -> None:
    world.client.put(
        f"/environments/{world.environment.id}/variables",
        json={
            "set": [
                {"name": "KEY", "kind": "secret", "value": "one"},
                {"name": "LEVEL", "kind": "plain", "value": "info"},
            ]
        },
        headers=world.h,
    ).raise_for_status()
    done = world.release()
    world.aws.tagged = [
        "arn:aws:ec2:eu-west-1:1:vpc/vpc-1",
        "arn:aws:rds:eu-west-1:1:snapshot:cp-x-final",
        "arn:aws:cloudfront::1:distribution/E1",
        "arn:aws:logs:eu-west-1:1:log-group:/cloudpilot/x",
    ]
    assert destroy(world)["status"] == "DESTROY_QUEUED"
    assert world.run("destroy") == "DESTROYED"
    gone = world.get(f"/deployments/{done['id']}")
    assert gone["url"] is None
    assert gone["destroy_check"]["clean"] is True
    assert gone["destroy_check"]["kept"] == ["arn:aws:rds:eu-west-1:1:snapshot:cp-x-final"]
    assert len(gone["destroy_check"]["indexed_but_gone"]) == 3
    assert world.aws.secrets == {}
    left = world.db.scalars(select(EnvironmentVariable.name)).all()
    assert left == ["LEVEL"]
    assert set(world.db.scalars(select(InfrastructureResource.status))) == {"DESTROYED"}
    environment = world.get(f"/environments/{world.environment.id}")
    assert (environment["url"], environment["has_infrastructure"]) == (None, False)
    destroy(world, 409)


def test_what_still_exists_is_listed_and_can_be_retried(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    done = world.release()
    vpc = "arn:aws:ec2:eu-west-1:1:vpc/vpc-1"
    world.aws.tagged, world.aws.live = [vpc], {vpc}
    monkeypatch.setattr(verify.time, "monotonic", iter(range(0, 10_000_000, 1000)).__next__)
    destroy(world)
    assert world.run("destroy") == "DESTROY_FAILED"
    failed = world.get(f"/deployments/{done['id']}")
    assert failed["error_code"] == "RESOURCES_REMAIN"
    assert failed["destroy_check"]["remaining"] == [vpc]
    world.aws.live.clear()
    destroy(world)
    assert world.run("destroy") == "DESTROYED"


def test_a_destroy_that_fails_can_be_retried(world: World) -> None:
    done = world.release()
    FakeWorkspace.fail = "destroy"
    destroy(world)
    assert world.run("destroy") == "DESTROY_FAILED"
    assert (
        "Destroy the environment again" in world.get(f"/deployments/{done['id']}")["error_message"]
    )
    FakeWorkspace.fail = None
    destroy(world)
    assert world.run("destroy") == "DESTROYED"


def test_images_go_with_the_last_environment(world: World) -> None:
    world.release()
    other = make_environment(world.db, world.project, world.account, name="second")
    assert len(world.aws.images) == 1
    destroy(world)
    assert world.run("destroy") == "DESTROYED"
    assert len(world.aws.images) == 1  # the other one may start from them
    other.archived_at = datetime.now(UTC)
    world.db.commit()
    world.release()
    destroy(world)
    assert world.run("destroy") == "DESTROYED"
    assert world.aws.images == {}


def test_cloudfront_lets_go_while_the_tasks_stop(world: World) -> None:
    world.release()
    FakeWorkspace.fail = "destroy"
    destroy(world)
    assert world.run("destroy") == "DESTROY_FAILED"
    assert world.aws.edge_open is False
    FakeWorkspace.fail = None
    destroy(world)
    assert world.run("destroy") == "DESTROYED"
    assert len(world.aws.called("cloudfront:UpdateDistribution")) == 1  # it was off already


def test_a_removal_does_not_depend_on_turning_it_off_early(world: World) -> None:
    world.release()
    world.aws.fail["cloudfront:UpdateDistribution"] = "PreconditionFailed"
    destroy(world)
    assert world.run("destroy") == "DESTROYED"


def test_destroy_asks_for_the_name_and_respects_the_protection(world: World) -> None:
    path = f"/environments/{world.environment.id}/destroy"
    assert "Nothing is deployed" in destroy(world, 409)["error"]["message"]
    world.release()
    assert (
        "Type the environment's name" in world.post(path, {"confirm": "x"}, 400)["error"]["message"]
    )
    world.environment.protected = True
    world.db.commit()
    assert "protected" in destroy(world, 409)["error"]["message"]


def test_destroy_replaces_a_waiting_plan_but_not_a_running_one(world: World) -> None:
    world.release()
    waiting = planned(world)
    assert destroy(world)["status"] == "DESTROY_QUEUED"
    assert world.get(f"/deployments/{waiting['id']}")["error_code"] == "SUPERSEDED"
    assert "wait for it" in destroy(world, 409)["error"]["message"]


# ───────────────────────── lists ─────────────────────────
def test_the_list_shows_every_environment_or_one(world: World) -> None:
    done = world.release()
    target = production(world)
    world.post(f"/deployments/{done['id']}/promote", {"environment_id": target}, status=201)
    path = f"/projects/{world.project.id}/deployments"
    everything = world.get(path)
    assert [(d["environment"]["name"], d["kind"]) for d in everything] == [
        ("prod", "promotion"),
        ("dev", "release"),
    ]
    assert "steps" not in everything[0]
    assert [d["id"] for d in world.get(f"{path}?environment_id={world.environment.id}")] == [
        done["id"]
    ]


def test_another_account_builds_the_same_recipe_again(world: World) -> None:
    source = world.release()
    other = make_account(world.db, world.team)
    other.aws_account_id = "111122223333"
    world.db.commit()
    environment = make_environment(world.db, world.project, other, name="prod")
    world.aws.images.clear()  # another registry
    promoted = world.post(
        f"/deployments/{source['id']}/promote", {"environment_id": str(environment.id)}, status=201
    )
    assert promoted["status"] == "SOURCE_QUEUED"


# ───────────────────────── cancelling what runs ─────────────────────────
def test_a_running_build_stops_when_somebody_cancels(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    created = world.deploy()
    world.run("source")
    path = f"/deployments/{created['id']}"
    from app.deploy import build

    def cancel_meanwhile(_: float) -> None:
        answer = world.post(f"{path}/cancel")
        assert (answer["status"], answer["cancel_requested"]) == ("BUILDING", True)

    world.aws.build_status = "IN_PROGRESS"
    monkeypatch.setattr(build.time, "sleep", cancel_meanwhile)
    assert world.run("plan") == "CANCELLED"
    assert len(world.aws.called("codebuild:StopBuild")) == 1
    assert world.get(path)["error_code"] == "CANCELLED"
    assert FakeWorkspace.made == []


def test_a_deployment_that_changes_aws_is_not_cancelled(world: World) -> None:
    created = world.deploy()
    world.run("source")
    world.run("plan")
    world.approve(created["id"])
    deployment = world.db.get(Deployment, uuid.UUID(created["id"]))
    assert deployment is not None
    deployment.status = "APPLYING"
    world.db.commit()
    assert (
        "Too late"
        in world.post(f"/deployments/{created['id']}/cancel", status=409)["error"]["message"]
    )


# ───────────────────────── limits of the account ─────────────────────────
def test_an_account_without_room_for_a_network_is_told_before_anything_starts(
    world: World,
) -> None:
    world.aws.networks = 5
    created = world.deploy()
    world.run("source")
    assert world.run("plan") == "BLOCKED"
    results = world.get(f"/deployments/{created['id']}")["policy_results"]
    [failed] = [r for r in results if not r["passed"]]
    assert "already has 5 networks in eu-west-1" in failed["message"]
    world.aws.fail["servicequotas:GetServiceQuota"] = "AccessDenied"
    world.aws.networks = 4  # and AWS does not say how many are allowed
    world.deploy()
    assert world.run("plan") == "AWAITING_APPROVAL"


# ───────────────────────── submodules ─────────────────────────
def test_the_build_gets_public_submodules(world: World) -> None:
    [repo] = world.github.repos.values()
    theirs = world.github.add_repo("other", "ui")
    commit = theirs.add_commit("main", "init", {"button.js": "ok"})
    hidden = world.github.add_repo("other", "secret", private=True)
    private = hidden.add_commit("main", "init", {"key.txt": "x"})
    sha = repo.commits["main"][0]["sha"]
    repo.files[sha][".gitmodules"] = (
        '[submodule "ui"]\n\tpath = web/ui\n\turl = https://github.com/other/ui.git\n'
        '[submodule "s"]\n\tpath = secret\n\turl = ../../other/secret\n'
        '[submodule "x"]\n\tpath = x\n\turl = https://git.acme.dev/x.git\n'
        '[submodule "gone"]\n\tpath = gone\n\turl = ../gone\n'
    )
    repo.submodules = {"web/ui": commit, "secret": private, "x": "0" * 40}
    created = world.deploy()
    assert world.run("source") == "QUEUED"
    [archive] = world.uploads.values()
    with tarfile.open(fileobj=io.BytesIO(archive)) as packed:
        names = packed.getnames()
    assert "web/ui/button.js" in names
    assert not any("key.txt" in name for name in names)
    output = steps(world.get(f"/deployments/{created['id']}"))["SOURCE"]["output_data"]
    assert output["submodules"] == ["web/ui"]
    assert set(output["missing_submodules"]) == {"secret", "x"}
    assert "not a public repository" in output["missing_submodules"]["secret"]


# ───────────────────────── a design with another commit ─────────────────────────
def test_a_design_is_deployed_only_with_a_commit_that_fits(world: World) -> None:
    [repo] = world.github.repos.values()
    repo.files[repo.add_commit("main", "all new")] = {
        "go.mod": "module shop\ngo 1.23\n",
        "cmd/main.go": 'package main\nimport "net/http"\n'
        'func main() { http.ListenAndServe(":8080", nil) }\n',
        "docker-compose.yml": "services:\n  billing: {build: ., ports: ['8080:8080']}\n",
        "Dockerfile": "FROM golang:1.23\nEXPOSE 8080\n",
    }
    found = world.db.scalar(select(Repository))
    assert found is not None
    started = world.post(f"/repositories/{found.id}/analyses", {"branch": "main"}, status=202)
    run_queued_job_inline(world.db, world.github, uuid.UUID(started["id"]))
    refused = world.deploy(400, analysis_id=started["id"])
    assert "which the design runs" in refused["error"]["message"]
