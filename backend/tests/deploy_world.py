"""A customer ready to deploy, and OpenTofu without OpenTofu. The plans are the ones the real stack
gives (tests/data/refresh_plans.py); AWS is tests/fake_aws.py."""

from __future__ import annotations

import json
import tempfile
import uuid
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, ClassVar

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.deploy import build, jobs, network, page, release, runner, verify
from app.deploy.tofu import RunResult, TofuError
from app.jobs import deployments as worker
from app.models import AWSAccount, Deployment, Environment, Project, Team, User
from tests.factories import (
    connected_repository,
    headers_for,
    make_account,
    make_environment,
    make_user,
    run_queued_job_inline,
)
from tests.fake_aws import FakeAWS
from tests.fakes import FakeGitHub

PLANS = Path(__file__).with_name("data") / "plans"
PLATFORM = "198.51.100.10/32"


@cache
def _plan_text(name: str) -> str:
    return (PLANS / f"{name}.json").read_text(encoding="utf-8")


def plan_for(environment_id: str, name: str = "private_postgres") -> dict[str, Any]:
    """The stack's real plan, for this environment."""
    text = _plan_text(name).replace("0b8f7f0e-0000-4000-8000-000000000001", environment_id)
    plan: dict[str, Any] = json.loads(text)
    return plan


def change(plan: dict[str, Any], address_part: str) -> dict[str, Any]:
    """The one planned change whose address contains ``address_part``."""
    found = [c for c in plan["resource_changes"] if address_part in c["address"]]
    assert len(found) == 1, (address_part, [c["address"] for c in plan["resource_changes"]])
    result: dict[str, Any] = found[0]["change"]
    return result


class FakeWorkspace:
    """Follows the runner through init, plan, apply and destroy. Class attributes say what goes
    wrong; ``made`` keeps every workspace of a test."""

    fail: ClassVar[str | None] = None  # create | plan | apply | destroy
    plan_name: ClassVar[str] = "private_postgres"
    break_rule: ClassVar[bool] = False
    # after the first apply a plan shows only what is new, like the real one
    remembers: ClassVar[bool] = False
    also_changes: ClassVar[dict[str, list[str]]] = {}  # address part -> actions
    applied: ClassVar[dict[str, Any] | None] = None
    made: ClassVar[list[FakeWorkspace]] = []

    def __init__(self, **values: Any) -> None:
        if self.fail == "create":
            raise RuntimeError("boom")
        self.values = values
        self.variables: dict[str, Any] = values["variables"]
        self.workdir = Path(tempfile.mkdtemp())
        self.destroyed = False
        type(self).made.append(self)

    @classmethod
    def reset(cls) -> None:
        cls.fail, cls.plan_name, cls.break_rule = None, "private_postgres", False
        cls.remembers, cls.also_changes, cls.applied, cls.made = False, {}, None, []

    def plan_key(self, plan_hash: str) -> str:
        return f"environments/{self.values['environment_id']}/plans/{plan_hash}.tfplan"

    def init(self) -> RunResult:
        return RunResult(0, ["Initializing the backend..."])

    def plan(self) -> tuple[Path, RunResult]:
        if self.fail == "plan":
            raise TofuError("plan", 1, ["Error: no such region"])
        path = self.workdir / "plan.tfplan"
        path.write_text(json.dumps(self.variables, sort_keys=True))
        return path, RunResult(0, ["Plan: 44 to add, 0 to change, 0 to destroy."])

    def show_json(self, plan: Path | None = None) -> dict[str, Any]:
        document = plan_for(self.values["environment_id"], self.plan_name)
        document["variables"]["region"]["value"] = self.values["region"]
        if self.plan_name == "private_postgres":
            [(_, app)] = self.variables["services"].items()
            document["variables"]["services"]["value"] = {"app": app}
            change(document, 'aws_ecs_task_definition.this["app"]')["after"].update(
                cpu=str(app["cpu"]), memory=str(app["memory"])
            )
            database = self.variables["database"]
            change(document, "aws_db_instance.this")["after"].update(
                instance_class=database["instance_class"],
                allocated_storage=database["storage_gb"],
                multi_az=database["multi_az"],
            )
        if self.break_rule:
            change(document, "aws_lb.this")["after"]["internal"] = False
        if self.remembers and self.applied is not None:
            self._only_news(document, self.applied)
        return document

    def _only_news(self, document: dict[str, Any], applied: dict[str, Any]) -> None:
        for item in document["resource_changes"]:
            news = item["type"] == "aws_ecs_task_definition" and (
                applied["services"] != self.variables["services"]
            )
            item["change"]["actions"] = ["delete", "create"] if news else ["no-op"]
            if item["type"] == "aws_cloudfront_distribution" and (
                applied["site"] != self.variables["site"]
            ):
                item["change"]["actions"] = ["update"]
        for part, actions in self.also_changes.items():
            change(document, part)["actions"] = actions

    def apply(self, plan: Path, report: Any = None) -> RunResult:
        if self.fail == "apply":
            raise TofuError("apply", 1, ["Error: creating RDS DB Instance: quota exceeded"])
        if report:
            report("module.network[0].aws_vpc.this: Creating...")
        type(self).applied = self.variables
        return RunResult(0, ["Apply complete! Resources: 44 added, 0 changed, 0 destroyed."])

    def destroy(self, report: Any = None) -> RunResult:
        if self.fail == "destroy":
            raise TofuError("destroy", 1, ["Error: deleting VPC: DependencyViolation"])
        self.destroyed = True
        return RunResult(0, ["Destroy complete! Resources: 44 destroyed."])

    def outputs(self) -> dict[str, Any]:
        return {
            "url": "https://d111.cloudfront.net",
            "health_url": "https://d111.cloudfront.net/health",
            "cloudfront_domain": "d111.cloudfront.net",
            "distribution_id": "EDGE1",
            "cluster_name": "cp-x",
            "services": {
                name: {
                    "service_name": f"cp-x-{name}",
                    "task_definition_arn": f"arn:aws:ecs:eu-west-1:1:task-definition/cp-x-{name}:"
                    f"{len(self.made)}",
                    "task_family": f"cp-x-{name}",
                    "min_tasks": service["min_tasks"],
                    "max_tasks": service["max_tasks"],
                }
                for name, service in self.variables["services"].items()
            },
            "log_group": "/cloudpilot/x",
            "for_guests": self._for_guests(),
            "subnet_ids": ["subnet-1"],
            "task_security_group_id": "sg-1",
        }

    def _for_guests(self) -> dict[str, Any] | None:
        doors = self.variables.get("doors")
        if not doors:
            return None
        return {
            "vpc_id": "vpc-1",
            "private_subnet_ids": ["subnet-3"],
            "task_subnet_ids": ["subnet-1"],
            "task_public_ip": True,
            "balancer": {"arn": "lb", "dns_name": "lb.aws", "security_group_id": "sg-guests"},
            "doors": {
                str(n): {"port": 14100 + n, "vpc_origin_id": f"vo_{n}"} for n in range(doors)
            },
        }

    def state_resources(self) -> list[dict[str, str]]:
        vpc = {"address": "module.network.aws_vpc.this", "type": "aws_vpc", "id": "vpc-1"}
        return [] if self.destroyed else [{**vpc, "arn": "arn:aws:ec2:eu-west-1:1:vpc/vpc-1"}]

    def cleanup(self) -> None: ...


@dataclass
class World:
    client: TestClient
    db: Session
    aws: FakeAWS
    github: FakeGitHub
    owner: User
    team: Team
    project: Project
    account: AWSAccount
    environment: Environment
    version_id: str
    h: dict[str, str]
    uploads: dict[str, bytes]

    # ───────────── the customer
    def post(self, path: str, body: dict[str, Any] | None = None, status: int = 200) -> Any:
        response = self.client.post(path, json=body or {}, headers=self.h)
        assert response.status_code == status, response.text
        return response.json()

    def get(self, path: str) -> Any:
        response = self.client.get(path, headers=self.h)
        assert response.status_code == 200, response.text
        return response.json()

    def deploy(self, status: int = 201, **values: Any) -> Any:
        body = {
            "environment_id": str(self.environment.id),
            "architecture_version_id": self.version_id,
        } | values
        return self.post(f"/projects/{self.project.id}/deployments", body, status)

    def approve(self, deployment_id: str) -> Any:
        current = self.get(f"/deployments/{deployment_id}")
        self.post(
            f"/deployments/{deployment_id}/approve",
            {"decision": "APPROVED", "plan_hash": current["plan_hash"]},
        )
        return self.post(f"/deployments/{deployment_id}/apply")

    # ───────────── CloudPilot's processes
    def run(self, expected: str) -> str:
        """Let the process that is responsible do the next job."""
        table = jobs.RUNNER_JOBS if expected in {"plan", "apply", "destroy"} else jobs.WORKER_JOBS
        claimed = jobs.claim(self.db, "test", table)
        assert claimed is not None, f"nothing to do for {expected}"
        deployment_id, action = claimed
        assert action == expected
        if table is jobs.RUNNER_JOBS:
            runner.execute(self.db, deployment_id, action)
        else:
            worker.execute(self.db, deployment_id, action, self.github.client())
        deployment = self.db.get(Deployment, deployment_id)
        assert deployment is not None
        return deployment.status

    def release(self, **values: Any) -> Any:
        """A whole successful deployment, from the request to the health check."""
        created = self.deploy(**values)
        if created["status"] == "SOURCE_QUEUED":
            assert self.run("source") == "QUEUED"
        assert self.run("plan") == "AWAITING_APPROVAL"
        self.approve(created["id"])
        assert self.run("apply") == "VERIFY_QUEUED"
        assert self.run("verify") == "SUCCESS"
        return self.get(f"/deployments/{created['id']}")


def build_world(
    client: TestClient,
    db: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
    files: dict[str, str] | None = None,
) -> World:
    aws = FakeAWS()
    aws.install(monkeypatch)
    FakeWorkspace.reset()
    monkeypatch.setattr(runner, "Workspace", FakeWorkspace)
    monkeypatch.setattr(network, "detected_ip", lambda: PLATFORM.removesuffix("/32"))
    monkeypatch.setattr(build.time, "sleep", lambda _: None)
    monkeypatch.setattr(release.time, "sleep", lambda _: None)
    uploads: dict[str, bytes] = {}

    def put(url: str, path: Path) -> None:
        uploads[url] = path.read_bytes()

    monkeypatch.setattr(worker, "_put", put)
    healthy = verify.HealthResult(True, "https://d111.cloudfront.net/health", 2, 200, 40)
    monkeypatch.setattr(verify, "http_health", lambda url, **_: healthy)
    monkeypatch.setattr(page, "look", lambda url, **_: None)
    owner = make_user(db, "Owner")
    team, project, repo = connected_repository(db, fake_github, owner, files)
    h = headers_for(owner)
    analysis = client.post(f"/repositories/{repo.id}/analyses", json={}, headers=h).json()["id"]
    assert run_queued_job_inline(db, fake_github, uuid.UUID(analysis)) == "SUCCESS"
    version = client.post(f"/analyses/{analysis}/architectures", json={}, headers=h)
    assert version.status_code == 201, version.text
    account = make_account(db, team)
    return World(
        client=client,
        db=db,
        aws=aws,
        github=fake_github,
        owner=owner,
        team=team,
        project=project,
        account=account,
        environment=make_environment(db, project, account),
        version_id=version.json()["id"],
        h=h,
        uploads=uploads,
    )
