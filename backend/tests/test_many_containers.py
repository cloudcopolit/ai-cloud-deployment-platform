"""An application of many containers on its way to AWS: what each is told, how the images are made,
and the order in which everything starts."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import tarfile
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock

import pytest
import yaml
from cloudpilot_ai.contracts import AnalysisReport

from app.core.errors import BadRequest
from app.deploy import (
    build,
    build_images,
    layers,
    preflight,
    quotas,
    release,
    source,
    stack,
    verify,
)
from app.deploy.onboarding import BUILDSPEC, MANY_SINCE
from app.deploy.recipe import recipe_of, recipes_for
from app.deploy.wiring import wire
from app.jobs.deployments import check_health
from app.models import AWSAccount, Environment, EnvironmentVariable, Project
from app.modules.environments.settings import defaults
from app.modules.environments.suggestions import suggest
from tests.factories import plan_with
from tests.fake_aws import REGION, FakeAWS, FakeSession, deploy_role_actions
from tests.fakes import tar_gz
from tests.test_deploy_aws_calls import OUTPUTS, service

SHA = "c" * 40
SIZE = {"cpu": 256, "memory": 512}
ORDERS: dict[str, Any] = {
    **SIZE,
    "role": "service",
    "container_port": 3006,
    "ports": ["80:3006"],
    "path": None,
    "names": ["orders"],
    "dockerfile": "Dockerfile",
    "context": ".",
    "image_of": "orders",
    "build_args": ["SERVICE=orders"],
    "after": ["setup", "queue"],
    "environment": [
        "DATABASE_URL=postgres://{{DB_USER}}:{{DB_PASSWORD}}@{{DB_HOST}}:{{DB_PORT}}/orders",
        "JWT_SECRET=${JWT_SECRET}",
        "SIGNING=${JWT_SECRET}",
        "LEVEL=info",
        "FROM=${SENDER-}",
        "SITE=https://${DOMAIN}/x",
        "KEY=${KEY}",
    ],
    "accepts": ["PROXY"],
}
QUEUE: dict[str, Any] = {
    **SIZE,
    "memory": 1024,
    "role": "store",
    "container_port": 5672,
    "ports": ["5672:5672"],
    "path": None,
    "names": ["queue"],
    "image": "rabbitmq:3.13.6",
    "image_of": "queue",
    "environment": ["PASS={{RANDOM_QUEUE}}"],
}
SETUP: dict[str, Any] = {
    **SIZE,
    "role": "job",
    "path": None,
    "names": ["setup"],
    "image": "postgres:17",
    "image_of": "setup",
    "arguments": ["sh", "-c", "true"],
}
GATE: dict[str, Any] = {
    **ORDERS,
    "path": "/",
    "names": ["gate"],
    "image_of": "orders",
    "environment": [],
    "accepts": [],
    "after": ["orders"],
}


@pytest.fixture
def aws(monkeypatch: pytest.MonkeyPatch) -> FakeAWS:
    for module in (build, release):
        monkeypatch.setattr(module.time, "sleep", lambda _: None)
    return FakeAWS()


@pytest.fixture
def session(aws: FakeAWS) -> FakeSession:
    return FakeSession(aws, REGION, deploy_role_actions())


def plan(**changes: Any) -> Any:
    return plan_with(
        ("setup", "ecs_service", SETUP),
        ("queue", "ecs_service", QUEUE),
        ("orders", "ecs_service", {**ORDERS, **changes}),
        ("gate", "ecs_service", GATE),
        ("secrets", "secrets_manager", {"random": ["QUEUE"]}),
        ("bucket-files", "bucket", {"name": "files", "public": True}),
    )


def variable(name: str, value: str | None) -> EnvironmentVariable:
    kind = "secret" if value is None else "plain"
    return EnvironmentVariable(name=name, kind=kind, plain_value=value)


def stack_input(size: Any = "development", *variables: EnvironmentVariable) -> dict[str, Any]:
    return stack.stack_variables(
        plan=plan(),
        settings=defaults(size),
        environment=Environment(id=uuid.uuid4(), name="dev"),
        secrets=Environment(id=uuid.uuid4(), name="dev", secret_arn="arn:s", secret_version_id="v"),
        project=Project(),
        account=AWSAccount(default_region=REGION),
        variables=list(variables),
        domain=None,
        platform_cidrs=[],
        images={"orders": "r/x@sha256:1"},
        site=None,
    )


# ───────────────────────── what each container is told ─────────────────────────
def test_a_container_gets_its_own_part_of_the_variables() -> None:
    found = stack_input(
        "development",
        variable("JWT_SECRET", None),
        variable("DOMAIN", "shop.example"),
        variable("LEVEL", "debug"),
        variable("FEATURE", "on"),
    )["services"]
    orders = found["orders"]
    assert orders["secrets"] == {"JWT_SECRET": "JWT_SECRET", "SIGNING": "JWT_SECRET"}
    assert orders["environment"] == {
        "DATABASE_URL": "postgres://{{DB_USER}}:{{DB_PASSWORD}}@{{DB_HOST}}:{{DB_PORT}}/orders",
        "LEVEL": "debug",  # a variable of the environment wins over the design
        "FROM": "",  # it may stay empty
        "SITE": "https://shop.example/x",
        "FEATURE": "on",  # nobody else's: for the whole application
    }  # KEY has no value: the container is not told a wrong one
    assert found["queue"]["environment"] == {
        "PASS": "{{RANDOM_QUEUE}}"
    }  # a store gets nothing more
    assert found["setup"]["environment"] == {}
    assert (orders["seen_as"], orders["ports"]) == ("orders", {"80": 3006})
    assert (orders["image"], found["gate"]["image"]) == ("r/x@sha256:1", "r/x@sha256:1")


def test_what_all_containers_share() -> None:
    small, large = stack_input(), stack_input("production")
    assert small["environment"] == {}  # nothing is for everybody
    assert small["buckets"] == {"files": {"public": True}}
    assert small["random_secrets"] == ["QUEUE"]
    assert (small["one_way_out"], small["keep_folders"], large["keep_folders"]) == (
        False,
        False,
        True,
    )
    # a store and a job run once however large the environment is, with the room they need
    assert [large["services"][n]["min_tasks"] for n in ("queue", "setup", "orders")] == [1, 1, 2]
    assert small["services"]["queue"]["memory"] == 1024


def test_an_older_release_brings_its_own_environment_back() -> None:
    today, earlier = stack_input(), stack_input()
    earlier["services"]["orders"]["environment"] = {"LEVEL": "old"}
    earlier["services"]["orders"]["memory"] = 4096
    back = stack.restored(today, earlier)["services"]["orders"]
    assert back["environment"] == {"LEVEL": "old"}
    assert back["memory"] == 512  # its size is the environment's


def test_a_secret_inside_a_longer_text_is_refused_with_the_way_out() -> None:
    mixed = plan(environment=["QUEUE_URL=amqp://me:${CLOUD_PASS}@cloud.example"])
    account = AWSAccount(onboarding_version=MANY_SINCE)
    secret = [variable("CLOUD_PASS", None)]
    [finding] = preflight.check_many(mixed, secret, account, on_server=False)
    assert finding.code == "SECRET_INSIDE_A_TEXT"
    whole = [*secret, variable("QUEUE_URL", None)]
    assert preflight.check_many(mixed, whole, account, on_server=False) == []


def test_the_place_has_to_know_applications_of_many_containers() -> None:
    old = AWSAccount(onboarding_version=MANY_SINCE - 1)
    assert [f.code for f in preflight.check_many(plan(), [], old, on_server=False)] == [
        "ONBOARDING_OUTDATED"
    ]
    assert [f.code for f in preflight.check_many(plan(), [], None, on_server=True)] == [
        "MANY_ON_A_SERVER"
    ]
    small = plan_with(("shop", "ecs_service", {"container_port": 80, "path": "/"}))
    assert preflight.check_many(small, [], old, on_server=False) == []


def test_the_inputs_of_a_small_application_do_not_change() -> None:
    inputs = {"shop": {"port": 80, "path": "/"}}
    small = plan_with(("shop", "ecs_service", {"container_port": 80, "path": "/"}))
    assert wire(small, dict(inputs), [variable("A", "1")]) == inputs


# ───────────────────────── images ─────────────────────────
def recipes(**changes: Any) -> dict[str, dict[str, Any]]:
    report = cast("AnalysisReport", SimpleNamespace(services=[]))
    made = recipes_for(report, plan(**changes), commit_sha=SHA, variables={})
    return {r["service"]: r for r in made}


def test_every_image_is_made_once_and_copies_are_kept() -> None:
    made = recipes()
    assert made.keys() == {"setup", "queue", "orders"}  # the gate runs the image of the orders
    assert made["orders"]["build_args"] == {"SERVICE": "orders"}
    assert made["orders"]["tag"].startswith(SHA[:12])
    assert made["queue"]["files"] == {".cloudpilot/queue.Dockerfile": "FROM rabbitmq:3.13.6\n"}
    assert made["queue"]["tag"].startswith("copy-")  # the same for every commit
    assert made["setup"]["tag"].startswith(SHA[:12])  # "17" is another image next month


def test_an_image_needs_something_to_be_made_of() -> None:
    [_, _, orders, *_] = plan(dockerfile=None).components
    with pytest.raises(BadRequest):
        recipe_of(orders, commit_sha=SHA)


REPOSITORY = {
    "api/Dockerfile": "FROM node:22-alpine AS base\nRUN x\nFROM base AS dev\n",
    "api/.dockerignore": "*\n!src\n",
    "ops/shop.conf": "listen 80;",
    "ops/rules/a.json": "{}",
    "ops/rules/deep/b.json": "{}",
}


def unpack(path: Path) -> dict[str, str]:
    with tarfile.open(path) as archive:
        files = [m for m in archive.getmembers() if m.isfile()]
        return {m.name: (archive.extractfile(m) or io.BytesIO()).read().decode() for m in files}


def test_files_that_compose_mounts_go_into_the_image(tmp_path: Path) -> None:
    fetched, packed = tmp_path / "in.tar.gz", tmp_path / "out.tar.gz"
    fetched.write_bytes(tar_gz(REPOSITORY, "acme-shop-1"))
    laid = ["ops/shop.conf:/etc/shop.conf", "ops/rules:/etc/rules"]
    made = recipes(dockerfile="api/Dockerfile", context="api", target="base", files=laid)
    added = layers.prepare(fetched, list(made.values()))
    source.pack(fetched, packed, added.files, None, added.copies)
    files = unpack(packed)
    [orders] = [b for b in json.loads(files[".cloudpilot/builds.json"]) if b["service"] == "orders"]
    assert (orders["context"], orders["target"]) == ("api", None)
    text = files[orders["dockerfile"]]
    assert text.startswith(REPOSITORY["api/Dockerfile"].rstrip())
    assert text.splitlines()[-3:] == [
        "FROM base",  # the stage that was asked for, and not the last one
        'COPY [".cloudpilot-files/orders/0/shop.conf", "/etc/shop.conf"]',
        'COPY [".cloudpilot-files/orders/1/", "/etc/rules/"]',
    ]
    ignored = files[f"{orders['dockerfile']}.dockerignore"]
    assert ignored.startswith("*\n!src\n")  # what the author leaves out stays out
    assert "!.cloudpilot-files/orders" in ignored
    assert files["api/.cloudpilot-files/orders/0/shop.conf"] == "listen 80;"
    assert files["api/.cloudpilot-files/orders/1/deep/b.json"] == "{}"
    assert files["ops/shop.conf"] == "listen 80;"  # it stays where it was as well


def test_a_file_goes_to_a_plain_path_only(tmp_path: Path) -> None:
    fetched = tmp_path / "in.tar.gz"
    fetched.write_bytes(tar_gz(REPOSITORY, "acme-shop-1"))
    for target in ("etc/x", "/etc/x\nRUN evil", '/x"'):
        bad = recipes(dockerfile="api/Dockerfile", files=[f"ops/shop.conf:{target}"])
        with pytest.raises(BadRequest):
            layers.prepare(fetched, [bad["orders"]])
    gone = recipes(dockerfile="none/Dockerfile", files=["ops/shop.conf:/x"])
    with pytest.raises(BadRequest):
        layers.prepare(fetched, [gone["orders"]])


def item(name: str, dockerfile: str = "Dockerfile", *, copy: bool = False) -> build.Build:
    recipe = {"dockerfile": dockerfile, "context": ".", "files": {"x": "FROM y"} if copy else {}}
    return build.Build(name, recipe, f"r/x:{name}")


def test_what_images_share_is_made_on_one_machine() -> None:
    one = [item(f"s{n}") for n in range(12)]
    copies = [item("queue", copy=True), item("setup", copy=True)]
    others = [item(f"o{n}", f"o{n}/Dockerfile") for n in range(6)]
    groups = build.grouped([*others, *copies, *one])
    assert len(groups) == build.MOST_AT_ONCE
    assert [b.service for b in groups[0]] == [b.service for b in one]
    assert sorted(b.service for g in groups for b in g) == sorted(
        b.service for b in [*one, *copies, *others]
    )


def test_each_image_of_a_group_has_its_own_state(aws: FakeAWS, session: FakeSession) -> None:
    group = [item("a"), item("b"), item("c"), item("d")]
    log = [
        "==> a: building",
        "==> a: ready after 9 s",
        "==> b: building",
        "==> c: failed after 1 s",
    ]
    said = build._states(group, "id", "BUILD", log)
    assert {n: p.phase for n, p in said.items()} == {
        "a": "COMPLETED",
        "b": "BUILD",
        "c": "FAILED",
        "d": "QUEUED",
    }
    seen: list[dict[str, build.BuildProgress]] = []
    build.run_builds(
        session,
        group,
        project="p",
        bucket="b",
        archive_sha256="0",
        deployment_id="d",
        sites_bucket="s",
        prefix="x",
        report=lambda progress: seen.append(dict(progress)),
        together=True,
    )
    [started] = [v["values"] for v in aws.builds.values()]
    assert (started["BUILD_SERVICES"], started["REPOSITORY"]) == ("a b c d", "r/x")
    assert seen[-1].keys() == {"a", "b", "c", "d"}


def test_the_build_makes_the_images_it_was_asked_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".cloudpilot").mkdir()
    (tmp_path / "Dockerfile").write_text("FROM node:22-alpine AS a\nFROM a\nFROM ghcr.io/x/y:1\n")
    builds = [
        {"service": n, "tag": n, "context": ".", "dockerfile": "Dockerfile", "target": t,
         "build_args": {"SERVICE": n}}
        for n, t in (("cart", None), ("orders", "prod"), ("other", None))
    ]  # fmt: skip
    (tmp_path / ".cloudpilot/builds.json").write_text(json.dumps(builds))
    ran: list[list[str]] = []
    busy = {"cart"}

    def run(words: list[str], log: Any) -> int:
        ran.append(words)
        if words[1] == "build" and "r/x:cart" in words and busy:
            busy.clear()
            log.write("toomanyrequests: You have reached your pull rate limit")
            return 1
        return 0

    monkeypatch.setattr(build_images, "run", run)
    monkeypatch.setattr(sys, "argv", ["build_images.py", str(tmp_path)])
    monkeypatch.setenv("BUILD_SERVICES", "cart orders")
    monkeypatch.setenv("REPOSITORY", "r/x")
    assert build_images.main() == 0
    made = [w for w in ran if w[1] == "build"]
    assert {w[w.index("-t") + 1] for w in made} == {"r/x:cart", "r/x:orders"}
    [again] = [w for w in made if "--build-context" in w]  # Amazon's copy of the base image
    assert "node:22-alpine=docker-image://public.ecr.aws/docker/library/node:22-alpine" in again
    [orders] = [w for w in made if "r/x:orders" in w]
    assert orders[orders.index("--target") + 1] == "prod"
    assert ["docker", "push", "--quiet", "r/x:cart"] in ran
    assert "==> cart: ready" in capsys.readouterr().out
    monkeypatch.setattr(build_images, "run", lambda words, log: 1)
    assert build_images.main() == 1


def test_the_script_arrives_in_the_build_as_it_is(tmp_path: Path) -> None:
    commands = yaml.safe_load(BUILDSPEC)["phases"]["build"]["commands"][0]
    text = commands.split("<<'END_OF_SCRIPT'\n")[1].split("END_OF_SCRIPT")[0]
    script = tmp_path / "script.py"
    script.write_text("\n".join(line.removeprefix("  ") for line in text.splitlines()))
    shell = tmp_path / "build.sh"
    shell.write_text(commands.replace("exec python3", "exec true"))
    checked = subprocess.run(["sh", "-n", str(shell)], check=False, capture_output=True)  # noqa: S603, S607
    assert checked.returncode == 0, checked.stderr
    compile(Path(build_images.__file__).read_text(), "x", "exec")
    assert "def official" in text


# ───────────────────────── the order ─────────────────────────
def many_outputs() -> dict[str, Any]:
    names = ("queue", "orders", "gate")
    return {
        **OUTPUTS,
        "services": {name: service(name) for name in names},
        "jobs": {"setup": {"task_definition_arn": "arn:td:setup:1", "task_family": "cp-setup"}},
        "task_public_ip": False,
    }


ORDER = {"orders": ["setup", "queue"], "gate": ["orders"]}


def started(aws: FakeAWS) -> list[str]:
    calls = [(name, kw) for name, kw in aws.calls if name in {"ecs:RunTask", "ecs:UpdateService"}]
    return [str(kw.get("service") or kw["taskDefinition"]) for _, kw in calls]


def test_a_first_release_starts_what_is_needed_first(aws: FakeAWS, session: FakeSession) -> None:
    seen: list[dict[str, Any]] = []
    result = release.roll_out(session, many_outputs(), after=ORDER, report=seen.append)
    assert result.ok
    order = started(aws)
    assert order.index("arn:td:setup:1") < order.index("cp-orders") < order.index("cp-gate")
    assert order.index("cp-queue") < order.index("cp-orders")
    assert seen[0]["waiting"] == ["orders", "gate"] or seen[0]["ready"]
    [task] = [kw for name, kw in aws.calls if name == "ecs:RunTask"]
    network = task["networkConfiguration"]["awsvpcConfiguration"]
    assert network["assignPublicIp"] == "DISABLED"  # it leaves through the NAT gateway
    assert "overrides" not in task
    # nothing of the empty version starts beside it, and from the next release on old copies stay
    assert set(map(tuple, aws.keeps.values())) == {(0, 100)}
    aws.keeps.clear()
    assert release.roll_out(session, many_outputs(), after=ORDER).ok
    assert aws.keeps == {}


def test_what_a_release_does_not_change_is_left_alone(aws: FakeAWS, session: FakeSession) -> None:
    """A second release began a new Kafka although nothing about it was new. Everybody lost the
    connection, and two applications never found back."""
    outputs = many_outputs()
    outputs["services"]["queue"] |= {"reads_secrets": False, "keeps_files": False}
    outputs["services"]["orders"] |= {"reads_secrets": True}  # they may be new under the same name
    assert release.roll_out(session, outputs, after=ORDER).ok
    aws.calls.clear()
    result = release.roll_out(session, outputs, after=ORDER)
    assert (result.ok, result.running) == (True, 3)
    assert started(aws) == ["arn:td:setup:1", "cp-gate", "cp-orders"]
    aws.calls.clear()
    outputs["services"]["queue"]["task_definition_arn"] = "arn:td:queue:3"
    assert release.roll_out(session, outputs, after=ORDER).ok
    assert "cp-queue" in started(aws)


def test_what_runs_already_is_not_waited_for(aws: FakeAWS, session: FakeSession) -> None:
    assert release.roll_out(session, many_outputs(), after=ORDER).ok
    aws.service_named("cp-gate")["desiredCount"] = 0  # it never worked, the others do
    aws.calls.clear()
    aws.rollout = "IN_PROGRESS"
    release.roll_out(session, many_outputs(), after=ORDER, timeout_s=0)
    assert "cp-gate" in started(aws)


def test_two_copies_never_write_to_the_same_folder(aws: FakeAWS, session: FakeSession) -> None:
    outputs = many_outputs()
    outputs["services"]["queue"] |= {"keeps_files": True}
    for _ in range(2):
        assert release.roll_out(session, outputs, after=ORDER).ok
    asked = [
        kw["deploymentConfiguration"]
        for name, kw in aws.calls
        if name == "ecs:UpdateService" and kw["service"] == "cp-queue"
    ]
    assert {(c["minimumHealthyPercent"], c["maximumPercent"]) for c in asked} == {(0, 100)}
    assert len(asked) == 2


def test_a_job_that_was_done_before_is_left_out(aws: FakeAWS, session: FakeSession) -> None:
    assert release.roll_out(session, many_outputs(), after=ORDER, skip=["setup"]).ok
    assert "arn:td:setup:1" not in started(aws)


def test_a_job_that_fails_stops_the_release(aws: FakeAWS, session: FakeSession) -> None:
    aws.command_exit = 3
    result = release.roll_out(session, many_outputs(), after=ORDER)
    assert not result.ok
    assert result.reason.startswith("setup did not succeed")
    assert "cp-orders" not in started(aws)


def test_a_command_finds_the_databases_that_a_job_makes(aws: FakeAWS, session: FakeSession) -> None:
    """Saleor: 'manage.py migrate' ran before the job that makes its database, and failed."""
    seen: list[dict[str, Any]] = []
    outputs = many_outputs()
    result, done = release.get_ready(session, outputs, ["gate"], after=ORDER, report=seen.append)
    assert (result is not None and result.ok, done) == (True, {"setup"})
    # orders needs the job and the queue, and gate waits for its command
    assert started(aws)[:2] == ["arn:td:setup:1", "cp-queue"]
    assert "cp-gate" not in started(aws)
    # gate does not run yet, and nobody says that it does
    assert not any("gate" in {*state["ready"], *state["starting"]} for state in seen)
    assert result is not None
    assert result.ready == ("orders", "queue", "setup")
    aws.calls.clear()
    # at the next release everything runs, and nobody is replaced before the command has worked
    result, done = release.get_ready(session, outputs, ["gate"], after=ORDER, skip=["setup"])
    assert (result, done, started(aws)) == (None, set(), [])
    assert release.get_ready(session, outputs, ["queue"], after=ORDER) == (None, set())
    aws.command_exit = 3
    result, _ = release.get_ready(session, outputs, ["orders"], after=ORDER)
    assert result is not None
    assert (result.failed, result.ready) == ("setup", ())
    assert result.reason.startswith("setup did not succeed")


def test_the_balancer_turns_to_the_container_that_the_release_has(
    aws: FakeAWS, session: FakeSession
) -> None:
    outputs = many_outputs()
    entrance = {"targetGroupArn": "arn:tg", "containerName": "entrance", "containerPort": 41080}
    outputs["services"]["gate"] |= {"load_balancers": [entrance]}
    before = {"targetGroupArn": "arn:tg", "containerName": "app", "containerPort": 80}
    aws.service_named("cp-gate")["loadBalancers"] = [before]

    def told() -> list[Any]:
        return [
            kw.get("loadBalancers")
            for name, kw in aws.calls
            if name == "ecs:UpdateService" and kw["service"] == "cp-gate" and "taskDefinition" in kw
        ]

    assert release.roll_out(session, outputs, after=ORDER).ok
    assert told() == [[entrance]]
    aws.calls.clear()
    aws.service_named("cp-gate")["loadBalancers"] = [entrance]
    assert release.roll_out(session, outputs, after=ORDER).ok
    assert told() == [None]
    aws.calls.clear()  # and back, when another part of the release fails
    aws.service_named("cp-gate")["loadBalancers"] = [before]
    aws.unhealthy = {"cp-orders"}
    outputs["services"]["orders"]["task_definition_arn"] = "arn:td:orders:9"
    assert not release.roll_out(session, outputs).ok
    assert told() == [[entrance], [before]]


def test_more_services_than_one_question_may_name(aws: FakeAWS, session: FakeSession) -> None:
    names = [f"s{n}" for n in range(23)]
    outputs = {**OUTPUTS, "services": {name: service(name) for name in names}}
    assert release.roll_out(session, outputs).running == 23
    asked = [kw["services"] for name, kw in aws.calls if name == "ecs:DescribeServices"]
    assert max(len(some) for some in asked) == 10


def test_a_container_that_never_gets_ready_is_named(
    aws: FakeAWS, session: FakeSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    aws.rollout = "IN_PROGRESS"
    result = release.roll_out(session, many_outputs(), after=ORDER, skip=["setup"], timeout_s=0)
    assert not result.ok
    assert result.reason.startswith("queue")


# ───────────────────────── limits, keys and addresses ─────────────────────────
def test_the_account_has_to_have_room_for_all_copies() -> None:
    aws = FakeAWS()
    session = FakeSession(aws, REGION, deploy_role_actions())
    many = {f"s{n}": {"cpu": 512, "min_tasks": 1} for n in range(12)}
    variables = {"services": {**many, "setup": {"cpu": 4096, "min_tasks": 1, "job": True}}}
    fits = quotas.compute_room(session, variables, REGION)
    assert fits is not None
    assert fits.passed
    assert "need 6 of the 6 vCPU" in fits.message
    variables["services"]["one-more"] = {"cpu": 256, "min_tasks": 1}
    too_many = quotas.compute_room(session, variables, REGION)
    assert too_many is not None
    assert not too_many.passed
    assert "6.25 vCPU" in too_many.message
    assert "Service Quotas" in too_many.message
    aws.vcpu_quota = 64
    assert quotas.compute_room(session, variables, REGION).passed  # type: ignore[union-attr]
    small = {"services": {"web": {"cpu": 256, "min_tasks": 2}}}
    assert quotas.compute_room(session, small, REGION) is None


def test_keys_the_configuration_asks_for_can_be_made_up() -> None:
    variables = [
        {"name": "NATIONAL_ID_HMAC", "secret": True, "generate": True},
        {"name": "PAYMENT_KEY", "secret": True, "generate": False},
    ]
    offered = suggest(["NATIONAL_ID_HMAC", "PAYMENT_KEY"], {"topology": {"variables": variables}})
    assert list(offered) == ["NATIONAL_ID_HMAC"]
    assert offered["NATIONAL_ID_HMAC"].is_made_up


def test_every_address_of_the_application_has_to_work(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = []

    def answer(url: str, **kw: Any) -> verify.HealthResult:
        asked.append((url, kw["known"]))
        return verify.HealthResult(passed="admin" not in url, url=url, attempts=1, status_code=502)

    monkeypatch.setattr(verify, "http_health", answer)
    places = {
        "files": {"health_url": "https://files.x/", "health_known": False},
        "admin": {"health_url": "https://admin.x/up", "health_known": True},
        "zone": {"health_url": "https://zone.x/", "health_known": True},
    }
    outputs = {"health_url": "https://app.x/", "health_known": True, "addresses": places}
    job = MagicMock()
    job.deployment.outputs, job.deployment.server_id = outputs, None
    check_health(job)
    assert asked == [("https://app.x/", True), ("https://admin.x/up", True)]
    assert "https://admin.x/up answered HTTP 502" in job.fail.call_args.args[2]
    asked.clear()
    del places["admin"]
    check_health(job)
    assert len(asked) == 3
    job.finish.assert_called_once_with("SUCCESS")
    assert job.deployment.health["url"] == "https://app.x/"


def test_a_container_that_ends_twice_is_not_waited_for(
    aws: FakeAWS, session: FakeSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(release.time, "sleep", lambda _: None)
    aws.rollout, aws.ends = "IN_PROGRESS", {"cp-queue": 2}
    seen: list[dict[str, Any]] = []
    result = release.roll_out(session, many_outputs(), after=ORDER, report=seen.append)
    assert not result.ok
    assert result.reason.startswith("queue: The application stopped")  # its own words, not ours
    assert "cp-orders" not in started(aws)


@pytest.mark.parametrize(
    ("log", "said"),
    [
        (
            [
                "            throw new Error('refuses to start')",
                "            ^",
                "Error: refuses to start. Set DEMO=true only for a closed demo",
                "    at loadConfig (/app/dist/config.js:25:19)",
                "Node.js v24.1.0",
            ],
            "Error: refuses to start. Set DEMO=true only for a closed demo",
        ),
        (
            [
                "Traceback (most recent call last):",
                "KeyError: 'A'",
                "app.Missing: x",
                "ValueError: B",
            ],
            "ValueError: B",
        ),
        (
            [
                "org.springframework.beans.factory.BeanCreationException: could not",
                "Caused by: java.lang.IllegalStateException: no key",
                "java.lang.RuntimeException: closing",
            ],
            "Caused by: java.lang.IllegalStateException: no key",
        ),
        (["panic: dial tcp: lookup db: no such host"], "panic: dial tcp: lookup db: no such host"),
        (["listening on 8080", "errors: 0 so far, all is well", "ready", "bye"], ""),
        (
            ["sh: 1: ulimit: error setting limit (Operation not permitted)"],
            "sh: 1: ulimit: error setting limit (Operation not permitted)",
        ),
        ([], ""),
    ],
)
def test_the_application_says_itself_why_it_ended(log: list[str], said: str) -> None:
    assert release.own_words(log) == said
