"""The adapters at the edge of deployments, without AWS: the OpenTofu workspace (against a fake
`tofu` executable), the proof of a destroy, and the loops of the runner and the worker."""

from __future__ import annotations

import hashlib
import json
import stat
import sys
import threading
import uuid
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.deploy import aws, jobs, runner, verify
from app.deploy import tofu as tofu_mod
from app.deploy.aws import TempCredentials
from app.deploy.progress import Progress
from tests.fake_aws import FakeAWS, FakeSession
from tests.fakes import FakeGitHub

CREDS = TempCredentials(
    "ASIAFAKEFAKEFAKEFAKE",
    "secret-part",
    "token-part",
    datetime.now(UTC) + timedelta(hours=1),
    "cp-x-plan-1",
)

FAKE_TOFU = r'''#!{python}
"""Records its argv and environment, and answers like tofu would."""
import json, os, sys
log = os.path.join(os.getcwd(), "calls.jsonl")
with open(log, "a") as fh:
    fh.write(json.dumps({{"argv": sys.argv[1:], "env": sorted(os.environ)}}) + "\n")
cmd = sys.argv[1]
if cmd == "plan":
    out = [a for a in sys.argv if a.startswith("-out=")][0][5:]
    open(out, "wb").write(b"PLANBYTES")
    print("Plan: 3 to add, 0 to change, 0 to destroy. AKIAABCDEFGHIJKLMNOP")
elif cmd == "show":
    if len(sys.argv) > 3:
        print(json.dumps({{"resource_changes": []}}))
    else:
        vpc = {{"mode": "managed", "address": "aws_vpc.this", "type": "aws_vpc",
               "values": {{"id": "vpc-1", "arn": "arn:vpc"}}}}
        data = {{"mode": "data", "address": "data.x", "type": "aws_x", "values": {{}}}}
        bucket = {{"mode": "managed", "address": "module.m.aws_s3_bucket.b",
                  "type": "aws_s3_bucket", "values": {{"id": "b"}}}}
        root = {{"resources": [vpc, data], "child_modules": [{{"resources": [bucket]}}]}}
        print(json.dumps({{"values": {{"root_module": root}}}}))
elif cmd == "output":
    outputs = {{"health_url": {{"value": "http://x/health", "sensitive": False}},
               "pw": {{"value": "s", "sensitive": True}}}}
    print(json.dumps(outputs))
elif cmd == "apply" and os.environ.get("FAIL_APPLY"):
    print("\n".join(["  + one of very many lines of the plan"] * 200))
    print("Error: boom password=hunter2hunter2", file=sys.stderr)
    sys.exit(1)
else:
    print(cmd + " ok")
'''


@pytest.fixture
def fake_tofu(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    library = tmp_path / "library"
    for part in ("stacks/web-app", "modules/network"):
        (library / part).mkdir(parents=True)
        (library / part / "main.tf").write_text("# part\n")
    exe = tmp_path / "tofu"
    exe.write_text(FAKE_TOFU.format(python=sys.executable))
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(tofu_mod, "LIBRARY_DIR", library)
    monkeypatch.setattr(tofu_mod, "TOFU", str(exe))
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setenv("CLOUDPILOT_AWS_SECRET_ACCESS_KEY", "must-never-reach-tofu")
    monkeypatch.setenv("AWS_ENDPOINT_URL", "http://localstack:4566")
    monkeypatch.setenv("HTTPS_PROXY", "http://egress-proxy:3128")
    return tmp_path


def workspace() -> tofu_mod.Workspace:
    return tofu_mod.Workspace(
        stack="web-app",
        environment_id="e-1",
        region="us-east-1",
        state_bucket="cloudpilot-state-1-ab",
        variables={"image": "x"},
        creds=aws.JobAccess(lambda: CREDS),
    )


def test_workspace_runs_tofu_with_a_minimal_environment(fake_tofu: Path) -> None:
    ws = workspace()
    assert json.loads((ws.workdir / "cloudpilot.auto.tfvars.json").read_text()) == {"image": "x"}
    assert (ws.workdir / "../../modules/network/main.tf").exists()  # as in the repository
    ws.init()
    path, result = ws.plan()
    assert path.read_bytes() == b"PLANBYTES"
    assert "AKIAABCDEFGHIJKLMNOP" not in " ".join(result.tail)  # masked
    assert tofu_mod.file_sha256(path) == hashlib.sha256(b"PLANBYTES").hexdigest()
    assert ws.show_json(path) == {"resource_changes": []}
    assert ws.outputs() == {"health_url": "http://x/health"}  # sensitive outputs dropped
    assert [r["address"] for r in ws.state_resources()] == [
        "aws_vpc.this",
        "module.m.aws_s3_bucket.b",
    ]
    ws.destroy()
    calls = [json.loads(line) for line in (ws.workdir / "calls.jsonl").read_text().splitlines()]
    init = calls[0]["argv"]
    assert "-backend-config=bucket=cloudpilot-state-1-ab" in init
    assert "-backend-config=key=environments/e-1/terraform.tfstate" in init
    assert "-backend-config=use_lockfile=true" in init
    env = set(calls[0]["env"])
    assert {"AWS_CONFIG_FILE", "AWS_SHARED_CREDENTIALS_FILE", "HTTPS_PROXY"} <= env
    assert "AWS_SECRET_ACCESS_KEY" not in env  # they stand in a file that is renewed
    assert not list(ws.library.glob("aws-credentials*"))  # and gone when tofu is
    assert "CLOUDPILOT_AWS_SECRET_ACCESS_KEY" not in env  # CloudPilot's own key never reaches tofu
    assert "AWS_ENDPOINT_URL" not in env  # nor the LocalStack endpoint
    assert ws.plan_key("abc") == "environments/e-1/plans/abc.tfplan"
    ws.cleanup()
    assert not ws.library.exists()


def test_failed_tofu_command_raises_with_a_sanitised_tail(
    fake_tofu: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAIL_APPLY", "1")
    monkeypatch.setattr(tofu_mod, "PASSTHROUGH", (*tofu_mod.PASSTHROUGH, "FAIL_APPLY"))
    ws = workspace()
    with pytest.raises(tofu_mod.TofuError) as exc:
        ws.apply(ws.workdir / "p")
    assert exc.value.step == "apply"
    assert "hunter2hunter2" not in " ".join(exc.value.tail)
    (line,) = exc.value.tail
    assert line.startswith("Error: boom")
    assert repr(CREDS).count("secret-part") == 0


def test_the_lines_of_an_apply_arrive_while_it_works(fake_tofu: Path) -> None:
    said: list[str] = []
    ws = workspace()
    result = ws.apply(ws.workdir / "p", said.append)
    assert (result.code, said, result.tail) == (0, ["apply ok"], ["apply ok"])


def test_a_failed_apply_that_is_watched_says_why(
    fake_tofu: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAIL_APPLY", "1")
    monkeypatch.setattr(tofu_mod, "PASSTHROUGH", (*tofu_mod.PASSTHROUGH, "FAIL_APPLY"))
    ws = workspace()
    said: list[str] = []
    with pytest.raises(tofu_mod.TofuError) as exc:
        ws.apply(ws.workdir / "p", said.append)
    assert len(said) == 200
    assert "Error: boom" in exc.value.tail[0]


def test_how_far_a_change_is() -> None:
    now = [0.0]
    shown: list[dict[str, Any]] = []
    progress = Progress(shown.append, every_s=3, clock=lambda: now[0])
    progress("Plan: 1 to add, 0 to change, 1 to destroy.")
    now[0] = 4
    progress("module.a.aws_vpc.this: Creating...")
    progress('module.a.aws_lb.this["web"]: Destroying... [id=x]')
    now[0] = 5
    progress("module.a.aws_vpc.this: Creation complete after 2s [id=vpc-1]")
    assert len(shown) == 2  # not for every line
    now[0] = 9
    progress('module.a.aws_lb.this["web"]: Still destroying... [id=x, 10s elapsed]')
    last = shown[-1]
    assert (last["done"], last["of"]) == (1, 2)
    assert last["working_on"] == ['module.a.aws_lb.this["web"]']
    assert not any("Still" in line for line in last["log_tail"])
    now[0] = 30
    progress('module.a.aws_lb.this["web"]: Still destroying... [id=x, 20s elapsed]')
    assert len(shown) == 3  # nothing new to say


def test_which_parts_are_there_and_which_was_refused() -> None:
    progress = Progress(lambda _: None)
    for line in (
        "module.network[0].aws_vpc.this: Creating...",
        "module.network[0].aws_vpc.this: Creation complete after 2s [id=vpc-1]",
        "module.database[0].aws_db_instance.this: Creating...",
        'module.services[0].aws_ecs_service.this["web"]: Creating...',
        "Error: creating RDS DB Instance (cp-x): InvalidParameterCombination, hunter2 is no password",
        "",
        "  with module.database[0].aws_db_instance.this,",
        '  on ../../modules/database/main.tf line 60, in resource "aws_db_instance" "this":',
        '│   with module.services[0].aws_ecs_service.this["web"],',
        "start again with care, please,",
    ):
        progress(line)
    state = progress.state()
    assert state["finished"] == ["module.network[0].aws_vpc.this"]
    assert state["refused"] == [
        "module.database[0].aws_db_instance.this",
        'module.services[0].aws_ecs_service.this["web"]',
    ]
    # addresses only: what AWS said stays in the log, which has its own rules
    assert "hunter2" not in str({**state, "log_tail": []})


def test_showing_never_stops_the_work() -> None:
    def broken(_: dict[str, Any]) -> None:
        raise RuntimeError("the database is away")

    Progress(broken)("module.a.aws_vpc.this: Creating...")


# ───────────────────────── identity ─────────────────────────
def test_platform_identity_comes_only_from_cloudpilot_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import settings

    monkeypatch.setattr(settings, "cloudpilot_aws_access_key_id", None)
    assert not aws.deploy_enabled()
    with pytest.raises(aws.DeployUnavailable):
        aws.platform_session()
    monkeypatch.setattr(settings, "cloudpilot_aws_access_key_id", "AKIAEXAMPLE")
    monkeypatch.setattr(settings, "cloudpilot_aws_secret_access_key", "x")
    session = aws.platform_session()
    sts = aws.client(session, "sts")
    # the containers' AWS_ENDPOINT_URL (LocalStack) is ignored for CloudPilot's own identity
    assert sts.meta.endpoint_url.startswith("https://sts")
    assert aws.session_for(CREDS, "us-east-1").region_name == "us-east-1"


# ───────────────────────── proof of a destroy ─────────────────────────
@pytest.fixture
def account(monkeypatch: pytest.MonkeyPatch) -> FakeAWS:
    fake = FakeAWS()
    fake.install(monkeypatch)
    return fake


def verified(account: FakeAWS, **options: Any) -> verify.CleanCheck:
    session = FakeSession(account, "us-east-1", ["*"])
    defaults: dict[str, Any] = {"name_prefix": "cp-x", "timeout_s": 0, "sleep": lambda _: None}
    return verify.verify_destroyed(session, "d", **(defaults | options))


def test_destroy_proof_separates_live_leftovers_from_a_lagging_index(account: FakeAWS) -> None:
    gone = [
        "arn:aws:ecs:us-east-1:1:task/cp-x-cluster/abc",
        "arn:aws:ecs:us-east-1:1:task-definition/cp-x-app:1",
        "arn:aws:secretsmanager:us-east-1:1:secret:cloudpilot/d/db-AbC",
        "arn:aws:rds:us-east-1:1:db:cp-x-db",
        "arn:aws:logs:us-east-1:1:log-group:/cloudpilot/d",
        # what the index still listed ~15 min after a real destroy (run 6, 2026-10-27)
        "arn:aws:ecs:us-east-1:1:service/cp-x-cluster/cp-x-app",
        "arn:aws:ecs:us-east-1:1:cluster/cp-x-cluster",
        "arn:aws:ec2:us-east-1:1:subnet/subnet-1",
        "arn:aws:ec2:us-east-1:1:security-group-rule/sgr-1",
        "arn:aws:ec2:us-east-1:1:security-group/sg-1",
        "arn:aws:ec2:us-east-1:1:internet-gateway/igw-1",
        "arn:aws:ec2:us-east-1:1:route-table/rtb-1",
        "arn:aws:elasticloadbalancing:us-east-1:1:loadbalancer/app/cp-x-alb/1",
        "arn:aws:elasticloadbalancing:us-east-1:1:targetgroup/cp-x-tg/1",
        "arn:aws:elasticloadbalancing:us-east-1:1:listener/app/cp-x-alb/1/2",
        "arn:aws:iam::1:role/cp-x-execution",
        "arn:aws:rds:us-east-1:1:subgrp:cp-x-db",
        "arn:aws:rds:us-east-1:1:pg:cp-x-db",
        "arn:aws:cloudfront::1:distribution/E1",
        "arn:aws:cloudfront::1:vpcorigin/vo_1",
    ]
    account.tagged = list(gone)
    check = verified(account, name_prefix="cp-x")
    assert check.clean
    assert sorted(check.indexed_but_gone) == sorted(gone)
    assert check.deleted_task_definitions == 1
    assert account.called("ecs:DeleteTaskDefinitions")[0]["taskDefinitions"] == ["arn:td:1"]

    vpc = "arn:aws:ec2:us-east-1:1:vpc/vpc-1"
    account.tagged = [vpc, "arn:aws:ec2:us-east-1:1:subnet/subnet-2"]
    account.live = {vpc}
    check = verified(account)
    assert not check.clean
    assert check.remaining == [vpc]
    assert check.indexed_but_gone == ["arn:aws:ec2:us-east-1:1:subnet/subnet-2"]


def test_everything_of_the_stack_is_recognised_while_it_exists(account: FakeAWS) -> None:
    account.tagged = [
        "arn:aws:ecs:us-east-1:1:service/cp-x-cluster/cp-x-app",
        "arn:aws:ecs:us-east-1:1:cluster/cp-x-cluster",
        "arn:aws:secretsmanager:us-east-1:1:secret:cloudpilot/d/db-AbC",
        "arn:aws:logs:us-east-1:1:log-group:/cloudpilot/d",
        "arn:aws:rds:us-east-1:1:db:cp-x-db",
        "arn:aws:iam::1:role/cp-x-execution",
        "arn:aws:cloudfront::1:distribution/E1",
        "arn:aws:elasticloadbalancing:us-east-1:1:loadbalancer/net/cp-x/1",
    ]
    account.live = set(account.tagged)
    account.secrets["x"] = {"arn": account.tagged[2], "labels": {}}
    assert verified(account).remaining == sorted(account.tagged)


def test_destroy_proof_never_counts_an_unanswered_check_as_gone(account: FakeAWS) -> None:
    unsure = [
        "arn:aws:iam::1:role/denied",  # AccessDenied is not "not found"
        "arn:aws:sqs:us-east-1:1:queue-x",  # a type with no check: trust the index
    ]
    account.tagged = list(unsure)
    account.fail["iam:GetRole"] = "AccessDenied"
    check = verified(account)
    assert not check.clean
    assert check.remaining == unsure


# ───────────────────────── the loops ─────────────────────────
def test_runner_loop_claims_runs_one_job_and_exits(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = uuid.uuid4()
    seen: list[tuple[uuid.UUID, str]] = []
    claims = iter([None, (job_id, "plan")])
    monkeypatch.setattr(runner, "SessionLocal", lambda: nullcontext(db_session))
    monkeypatch.setattr(jobs, "sweep", lambda db: 0)
    monkeypatch.setattr(jobs, "claim", lambda db, owner, table, **_: next(claims))

    def execute(db: Session, deployment_id: uuid.UUID, action: str) -> str:
        seen.append((deployment_id, action))
        return "AWAITING_APPROVAL"

    monkeypatch.setattr(runner, "execute", execute)
    assert runner.run(once=True, poll_s=0) == 0
    assert seen == [(job_id, "plan")]


def test_runner_loop_stops_when_asked(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    stop = threading.Event()
    monkeypatch.setattr(runner, "SessionLocal", lambda: nullcontext(db_session))
    monkeypatch.setattr(jobs, "sweep", lambda db: 0)
    monkeypatch.setattr(jobs, "claim", lambda db, owner, table, **_: stop.set())
    assert runner.run(once=False, poll_s=0, stop=stop) == 0


def test_the_worker_takes_deployment_steps_before_analyses(
    db_session: Session, fake_github: FakeGitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.jobs import deployments, worker

    job_id = uuid.uuid4()
    seen: list[str] = []
    monkeypatch.setattr(worker, "SessionLocal", lambda: nullcontext(db_session))
    monkeypatch.setattr(jobs, "claim", lambda db, owner, table, **_: (job_id, "source"))
    monkeypatch.setattr(deployments, "execute", lambda db, id_, action, github: seen.append(action))
    monkeypatch.setattr(worker, "get_github_client", fake_github.client)
    assert worker.run(threading.Event(), once=True) == 1
    assert seen == ["source"]


def test_client_ip_trusts_forwarded_for_only_from_trusted_proxies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from starlette.requests import Request

    from app.core.config import settings
    from app.core.ratelimit import client_ip

    def request(peer: str, forwarded: str) -> Request:
        return Request(
            {
                "type": "http",
                "client": (peer, 1),
                "headers": [(b"x-forwarded-for", forwarded.encode())],
            }
        )

    monkeypatch.setattr(settings, "trusted_proxies", "10.0.0.2")
    assert client_ip(request("10.0.0.2", "203.0.113.7, 10.0.0.2")) == "203.0.113.7"
    assert (
        client_ip(request("198.51.100.1", "203.0.113.7")) == "198.51.100.1"
    )  # spoofed header ignored
    assert client_ip(request("10.0.0.2", "not-an-ip")) == "10.0.0.2"
    # what a visitor puts into the header himself stands before what our proxy saw
    assert client_ip(request("10.0.0.2", "1.1.1.1, 203.0.113.7")) == "203.0.113.7"
    monkeypatch.setattr(settings, "trusted_proxies", "10.60.0.0/16")
    assert client_ip(request("10.60.10.4", "203.0.113.7, 10.60.11.9")) == "203.0.113.7"
