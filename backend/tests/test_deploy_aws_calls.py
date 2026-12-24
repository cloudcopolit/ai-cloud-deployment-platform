"""The single AWS steps of a deployment and what they say when something goes wrong."""

from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any

import boto3
import pytest

from app.core.config import settings
from app.deploy import aws as aws_module
from app.deploy import build, domains, release, secrets_store, stack
from app.models import AWSAccount, Environment, Project
from app.modules.environments.settings import merged
from tests.factories import plan_with
from tests.fake_aws import REGION, FakeAWS, FakeSession, deploy_role_actions


def service(name: str, *, least: int = 1, most: int = 1) -> dict[str, Any]:
    return {
        "service_name": f"cp-{name}",
        "task_definition_arn": f"arn:td:{name}:2",
        "task_family": f"cp-{name}",
        "min_tasks": least,
        "max_tasks": most,
    }


OUTPUTS: dict[str, Any] = {
    "cluster_name": "c",
    "services": {"app": service("app")},
    "log_group": "/cloudpilot/x",
    "subnet_ids": ["subnet-1"],
    "task_security_group_id": "sg-1",
}
RECIPE = {
    "output": "image",
    "context": ".",
    "dockerfile": "Dockerfile",
    "build_args": {"NEXT_PUBLIC_A": "1"},
}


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
    plan = plan_with(
        ("shop", "ecs_service", {"container_port": 80, "path": "/", "health_path": "/up"}),
        (
            "mail",
            "ecs_service",
            {"path": None, "command": "celery -A x worker", "image_of": "shop"},
        ),
        ("site", "s3", {}),
        ("cache", "elasticache", {}),
    )
    big = {"cpu": 1024, "memory": 2048, "min_tasks": 3, "max_tasks": 9}
    values = stack.stack_variables(
        plan=plan,
        settings=merged("production", {}, {"services": {"shop": big}}),
        environment=Environment(id=uuid.uuid4(), name="dev"),
        secrets=Environment(id=uuid.uuid4(), name="dev"),
        project=Project(),
        account=AWSAccount(default_region=REGION),
        variables=[],
        domain=None,
        platform_cidrs=["192.0.2.1/32"],
        images={"shop": "r/x@sha256:1"},
        site=None,
    )
    assert set(values) == declared
    assert values["database"] is None
    assert values["cache"] == {"node_type": "cache.t4g.micro", "standby": True}
    shop, mail = values["services"]["shop"], values["services"]["mail"]
    assert {name: shop[name] for name in big} == big
    assert shop["image"] == mail["image"] == "r/x@sha256:1"
    assert mail["command"] == ["celery", "-A", "x", "worker"]
    assert (mail["port"], mail["min_tasks"], mail["max_tasks"]) == (None, 1, 1)  # runs once
    assert values["allowed_cidrs"] == ["192.0.2.1/32"]


def test_aws_takes_every_description_of_a_security_group() -> None:
    """An apostrophe is refused, and only when the rule is made: a plan does not say so."""
    folder = Path(__file__).parents[2] / "infrastructure/opentofu"
    texts = [
        text
        for file in folder.rglob("*.tf")
        for body in re.findall(
            r'^resource "aws_(?:vpc_)?security_group\w*" "\w+" \{(.*?)^\}',
            file.read_text(),
            re.M | re.S,
        )
        for text in re.findall(r'description\s*=\s*"(.*)"$', body, re.M)
    ]
    assert len(texts) > 5
    refused = [
        t for t in texts if not re.fullmatch(r"[a-zA-Z0-9. _\-:/()#,@\[\]+=&;{}!$*]{1,255}", t)
    ]
    assert refused == []


def test_the_upload_address_is_the_one_of_the_region(monkeypatch: pytest.MonkeyPatch) -> None:
    """S3 sends young buckets on from the address for all regions, where the signature is void."""
    monkeypatch.setattr(settings, "cloudpilot_aws_endpoint_url", None)
    session = boto3.session.Session("AKIAIOSFODNN7EXAMPLE", "x" * 40, region_name="eu-west-1")
    url = aws_module.upload_url(session, "cloudpilot-state-1", "source/a.tar.gz", 60)
    assert url.startswith(
        "https://cloudpilot-state-1.s3.eu-west-1.amazonaws.com/source/a.tar.gz?X-Amz-"
    )


# ───────────────────────── build ─────────────────────────
def run_builds(session: FakeSession, seen: list[dict[str, str]], *builds: build.Build) -> int:
    return build.run_builds(
        session,
        list(builds) or [build.Build("web", RECIPE, "1.dkr.ecr/cloudpilot/x:tag")],
        project="cloudpilot-build-x",
        bucket="b",
        archive_sha256="0" * 64,
        deployment_id="d-1",
        sites_bucket="sites",
        prefix="p1",
        report=lambda progress: seen.append({n: p.phase for n, p in progress.items()}),
    )


def test_a_build_reports_while_it_runs(aws: FakeAWS, session: FakeSession) -> None:
    aws.images["cloudpilot/x"] = {}
    seen: list[dict[str, str]] = []
    run_builds(session, seen)
    assert seen == [{"web": "BUILD"}, {"web": "COMPLETED"}]
    (started,) = aws.called("codebuild:StartBuild")
    values = {v["name"]: v["value"] for v in started["environmentVariablesOverride"]}
    assert (values["BUILD_ARGS"], values["NEXT_PUBLIC_A"]) == ("NEXT_PUBLIC_A", "1")
    assert values["OUTPUT"] == "image"
    assert started["idempotencyToken"] == "d-1-0"


def test_images_and_a_site_are_built_at_the_same_time(aws: FakeAWS, session: FakeSession) -> None:
    aws.images["cloudpilot/x"] = {}
    site = {**RECIPE, "output": "site", "build_args": {}}
    seen: list[dict[str, str]] = []
    builds = [
        build.Build("api", RECIPE, "1.dkr.ecr/cloudpilot/x:one"),
        build.Build("web", site, "1.dkr.ecr/cloudpilot/x:two"),
    ]
    run_builds(session, seen, *builds)
    assert seen[0] == {"api": "BUILD", "web": "BUILD"}
    assert set(aws.images["cloudpilot/x"]) == {"one"}
    published = build.site_release(session, "sites", "p1", "two")
    assert published is not None
    assert published["release"].startswith("p1/")
    assert published["spa"] is True
    assert build.site_release(session, "sites", "p1", "never") is None


def test_one_failed_build_stops_the_others(aws: FakeAWS, session: FakeSession) -> None:
    aws.build_status = "FAILED"
    builds = [build.Build(n, RECIPE, f"1.dkr.ecr/cloudpilot/x:{n}") for n in ("api", "web")]
    with pytest.raises(build.BuildFailed, match="api: The image did not build"):
        run_builds(session, [], *builds)
    assert len(aws.called("codebuild:StopBuild")) == 1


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
        run_builds(session, [])


def test_a_build_that_never_ends_is_stopped(
    aws: FakeAWS, session: FakeSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    never_ends(monkeypatch, build)
    with pytest.raises(build.BuildFailed, match="longer than 40 minutes"):
        run_builds(session, [])
    assert aws.called("codebuild:StopBuild")


def test_logs_that_do_not_exist_yet_are_empty(aws: FakeAWS, session: FakeSession) -> None:
    aws.images["cloudpilot/x"] = {}
    aws.fail["logs:GetLogEvents"] = "ResourceNotFoundException"
    run_builds(session, [])  # and nothing breaks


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
    result = release.run_command(session, OUTPUTS, "app", "migrate")
    assert not result.ok
    assert "RESOURCE:ENI" in result.reason


def test_a_command_that_never_ends_is_stopped(
    aws: FakeAWS, session: FakeSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    aws.live = {"arn:aws:ecs:x:1:task/c/release-1"}
    never_ends(monkeypatch, release)
    result = release.run_command(session, OUTPUTS, "app", "migrate")
    assert (result.ok, "15 minutes" in result.reason) == (False, True)
    assert aws.called("ecs:StopTask")


def test_a_rollout_keeps_the_size_the_load_asked_for(aws: FakeAWS, session: FakeSession) -> None:
    outputs = {**OUTPUTS, "services": {"app": service("app", least=1, most=6)}}
    aws.service_named("cp-app")["desiredCount"] = 4  # autoscaling added tasks
    result = release.roll_out(session, outputs)
    assert (result.ok, result.running) == (True, 4)
    aws.service["desiredCount"] = 9
    assert release.roll_out(session, outputs).running == 6


def test_a_rollout_ends_when_the_new_tasks_serve(
    aws: FakeAWS, session: FakeSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.fake_aws import FakeClient

    looks: list[str] = []

    def describe(self: Any, aws: FakeAWS, **kw: Any) -> dict[str, Any]:
        state = aws.service_named("cp-app")
        ours = {**state["deployments"][0], "desiredCount": 1, "runningCount": 1}
        target = {"loadBalancers": [{"targetGroupArn": "arn:tg"}], "runningCount": 2}
        return {"services": [{**state, **target, "deployments": [ours]}]}

    def tasks(self: Any, aws: FakeAWS, **kw: Any) -> dict[str, Any]:
        network = {"networkInterfaces": [{"privateIpv4Address": "10.42.0.9"}]}
        return {"tasks": [{"containers": [network]}]}

    def health(self: Any, aws: FakeAWS, **kw: Any) -> dict[str, Any]:
        looks.append("healthy" if len(looks) > 1 else "initial")
        old = {"Target": {"Id": "10.42.0.4"}, "TargetHealth": {"State": "healthy"}}
        new = {"Target": {"Id": "10.42.0.9"}, "TargetHealth": {"State": looks[-1]}}
        return {"TargetHealthDescriptions": [old, new]}

    monkeypatch.setattr(FakeClient, "_ecs__describe_services", describe)
    monkeypatch.setattr(FakeClient, "_ecs__describe_tasks", tasks)
    monkeypatch.setattr(FakeClient, "_elbv2__describe_target_health", health, raising=False)
    result = release.roll_out(session, OUTPUTS)
    assert (result.ok, looks) == (True, ["initial", "initial", "healthy"])


def test_the_reason_of_a_failed_rollout_comes_from_the_task(
    aws: FakeAWS, session: FakeSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.fake_aws import FakeClient

    aws.rollout, aws.command_exit = "FAILED", 137
    result = release.roll_out(session, OUTPUTS)
    assert "exit code 137" in result.reason
    assert result.log == ["a line of app/app/app-9"]
    monkeypatch.setattr(FakeClient, "_ecs__list_tasks", lambda self, aws, **kw: {"taskArns": []})
    result = release.roll_out(session, OUTPUTS)
    assert (result.reason, result.log) == ("ECS replaced it", [])


def test_a_release_of_several_services_is_all_or_nothing(
    aws: FakeAWS, session: FakeSession
) -> None:
    outputs = {**OUTPUTS, "services": {"api": service("api"), "worker": service("worker")}}
    assert release.roll_out(session, outputs).ok
    aws.unhealthy = {"cp-worker"}
    newer = {
        name: {**s, "task_definition_arn": "arn:td:3"} for name, s in outputs["services"].items()
    }
    result = release.roll_out(session, {**OUTPUTS, "services": newer})
    assert (result.ok, result.rolled_back) == (False, True)
    assert result.reason.startswith("worker: ")
    assert (result.failed, "worker" in result.ready) == ("worker", False)
    # the healthy one went back to the version that belongs to the running worker
    assert aws.services["cp-api"]["taskDefinition"] == "arn:td:api:2"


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
