"""The single AWS steps of a deployment and what they say when something goes wrong."""

from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any

import pytest

from app.deploy import build, domains, release, secrets_store, stack
from app.models import AWSAccount, Environment, Project
from app.modules.environments.settings import defaults
from tests.fake_aws import REGION, FakeAWS, FakeSession, deploy_role_actions

OUTPUTS = {
    "cluster_name": "c",
    "service_name": "s",
    "task_definition_arn": "arn:td:2",
    "log_group": "/cloudpilot/x",
    "subnet_ids": ["subnet-1"],
    "task_security_group_id": "sg-1",
}
RECIPE = {"context": ".", "dockerfile": "Dockerfile", "build_args": {"NEXT_PUBLIC_A": "1"}}


@pytest.fixture
def aws(monkeypatch: pytest.MonkeyPatch) -> FakeAWS:
    for module in (build, release):
        monkeypatch.setattr(module.time, "sleep", lambda _: None)
    return FakeAWS()


@pytest.fixture
def session(aws: FakeAWS) -> FakeSession:
    """With exactly what the onboarding stack permits."""
    return FakeSession(aws, REGION, deploy_role_actions())


def never_ends(monkeypatch: pytest.MonkeyPatch, module: Any) -> None:
    monkeypatch.setattr(module.time, "monotonic", iter(range(0, 10**9, 10_000)).__next__)


# ───────────────────────── stack ─────────────────────────
def test_the_stack_gets_the_variables_it_declares() -> None:
    folder = Path(__file__).parents[2] / "infrastructure/opentofu/stacks/web-app"
    declared = set(re.findall(r'^variable "(\w+)"', (folder / "variables.tf").read_text(), re.M))
    config = {"container_port": 80, "health_path": "/"}
    values = stack.stack_variables(
        plan={"components": [{"type": "ecs_service", "config": config}]},
        settings=defaults("development"),
        environment=Environment(id=uuid.uuid4(), name="dev"),
        project=Project(),
        account=AWSAccount(default_region=REGION),
        variables=[],
        domain=None,
        platform_cidrs=["192.0.2.1/32"],
        image=None,
    )
    assert set(values) == declared
    assert values["database"] is None
    assert values["allowed_cidrs"] == ["192.0.2.1/32"]


# ───────────────────────── build ─────────────────────────
def run_build(session: FakeSession, seen: list[build.BuildProgress]) -> int:
    return build.run_build(
        session,
        project="cloudpilot-build-x",
        bucket="b",
        archive_sha256="0" * 64,
        deployment_id="d-1",
        image="1.dkr.ecr/cloudpilot/x:tag",
        recipe=RECIPE,
        report=seen.append,
    )


def test_a_build_reports_while_it_runs(aws: FakeAWS, session: FakeSession) -> None:
    aws.images["cloudpilot/x"] = {}
    seen: list[build.BuildProgress] = []
    run_build(session, seen)
    assert [p.phase for p in seen] == ["BUILD", "COMPLETED"]
    (started,) = aws.called("codebuild:StartBuild")
    values = {v["name"]: v["value"] for v in started["environmentVariablesOverride"]}
    assert (values["BUILD_ARGS"], values["NEXT_PUBLIC_A"]) == ("NEXT_PUBLIC_A", "1")
    assert started["idempotencyToken"] == "d-1"


@pytest.mark.parametrize(
    ("status", "phase", "words"),
    [
        ("FAILED", "BUILD", "the log shows the command"),
        ("FAILED", "PRE_BUILD", "could not fetch the source"),
        ("FAILED", "POST_BUILD", "could not be stored"),
        ("TIMED_OUT", "BUILD", "time limit"),
    ],
)
def test_a_failed_build_names_the_part_that_failed(
    aws: FakeAWS, session: FakeSession, status: str, phase: str, words: str
) -> None:
    aws.build_status, aws.build_phase = status, phase
    with pytest.raises(build.BuildFailed, match=words):
        run_build(session, [])


def test_a_build_that_never_ends_is_stopped(
    aws: FakeAWS, session: FakeSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    never_ends(monkeypatch, build)
    with pytest.raises(build.BuildFailed, match="longer than 40 minutes"):
        run_build(session, [])
    assert aws.called("codebuild:StopBuild")


def test_logs_that_do_not_exist_yet_are_empty(aws: FakeAWS, session: FakeSession) -> None:
    aws.images["cloudpilot/x"] = {}
    aws.fail["logs:GetLogEvents"] = "ResourceNotFoundException"
    seen: list[build.BuildProgress] = []
    run_build(session, seen)
    assert seen[-1].log == []


def test_the_registry_is_created_once(aws: FakeAWS, session: FakeSession) -> None:
    first = build.ensure_repository(session, "cloudpilot/x", {"a": "b"})
    assert build.ensure_repository(session, "cloudpilot/x", {"a": "b"}) == first
    (created,) = aws.called("ecr:CreateRepository")
    assert created["imageTagMutability"] == "IMMUTABLE"


# ───────────────────────── release ─────────────────────────
def test_a_command_that_cannot_start_says_why(
    session: FakeSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.fake_aws import FakeClient

    answer = {"tasks": [], "failures": [{"reason": "RESOURCE:ENI"}]}
    monkeypatch.setattr(FakeClient, "_ecs__run_task", lambda self, aws, **kw: answer)
    result = release.run_command(session, OUTPUTS, "migrate")
    assert not result.ok
    assert "RESOURCE:ENI" in result.reason


def test_a_command_that_never_ends_is_stopped(
    aws: FakeAWS, session: FakeSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    aws.live = {"arn:aws:ecs:x:1:task/c/release-1"}
    never_ends(monkeypatch, release)
    result = release.run_command(session, OUTPUTS, "migrate")
    assert (result.ok, "15 minutes" in result.reason) == (False, True)
    assert aws.called("ecs:StopTask")


def test_a_rollout_keeps_the_size_the_load_asked_for(aws: FakeAWS, session: FakeSession) -> None:
    aws.service["desiredCount"] = 4  # autoscaling added tasks
    result = release.roll_out(session, OUTPUTS, min_tasks=1, max_tasks=6)
    assert (result.ok, result.running) == (True, 4)
    aws.service["desiredCount"] = 9
    assert release.roll_out(session, OUTPUTS, min_tasks=1, max_tasks=6).running == 6


def test_the_reason_of_a_failed_rollout_comes_from_the_task(
    aws: FakeAWS, session: FakeSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.fake_aws import FakeClient

    aws.rollout, aws.command_exit = "FAILED", 137
    result = release.roll_out(session, OUTPUTS, min_tasks=1, max_tasks=1)
    assert "exit code 137" in result.reason
    assert result.log == ["a line of app/app/app-9"]
    monkeypatch.setattr(FakeClient, "_ecs__list_tasks", lambda self, aws, **kw: {"taskArns": []})
    result = release.roll_out(session, OUTPUTS, min_tasks=1, max_tasks=1)
    assert (result.reason, result.log) == ("ECS replaced it", [])


# ───────────────────────── secrets and certificates ─────────────────────────
def test_the_version_before_the_live_one_is_kept(aws: FakeAWS, session: FakeSession) -> None:
    def write(value: str) -> secrets_store.SecretVersion:
        return secrets_store.write(session, environment_id="e", changes={"A": value}, tags={})

    versions = [write(v) for v in ("1", "2", "3")]
    arn = versions[0].arn
    for version in versions:
        secrets_store.keep_version(session, arn, version.version_id)
        secrets_store.keep_version(session, arn, version.version_id)  # twice changes nothing
    labels = aws.secrets["cloudpilot/e/app"]["labels"]
    assert labels[secrets_store.LIVE] == versions[2].version_id
    assert labels[secrets_store.PREVIOUS] == versions[1].version_id
    secrets_store.keep_version(session, arn, versions[1].version_id)  # a rollback
    assert labels[secrets_store.LIVE] == versions[1].version_id
    assert secrets_store.version_exists(session, arn, versions[1].version_id)
    assert not secrets_store.version_exists(session, arn, "v99")
    assert not secrets_store.version_exists(session, "arn:gone", "v1")


def test_what_is_gone_already_can_be_deleted_again(session: FakeSession) -> None:
    secrets_store.delete(session, "never-existed")
    domains.delete(session, "arn:aws:acm:us-east-1:1:certificate/none")


def test_other_aws_errors_are_not_hidden(aws: FakeAWS, session: FakeSession) -> None:
    aws.fail = dict.fromkeys(
        [
            "secretsmanager:DeleteSecret",
            "secretsmanager:GetSecretValue",
            "secretsmanager:ListSecretVersionIds",
            "acm:DeleteCertificate",
            "ecr:DescribeImages",
            "ecr:DescribeRepositories",
        ],
        "ThrottlingException",
    )
    calls = [
        lambda: secrets_store.delete(session, "e"),
        lambda: secrets_store.write(session, environment_id="e", changes={}, tags={}),
        lambda: secrets_store.version_exists(session, "a", "v"),
        lambda: domains.delete(session, "a"),
        lambda: build.image_digest(session, "r", "t"),
        lambda: build.ensure_repository(session, "r", {}),
    ]
    for call in calls:
        with pytest.raises(Exception, match="ThrottlingException"):
            call()
