"""The deploy runner's only way out (docker/egress-proxy). The list of hosts follows from what the
role in a customer's account may do: every service of the role is reached, and nothing else."""

from __future__ import annotations

import json
import re
from pathlib import Path

import boto3
import pytest

from app.deploy.onboarding import OnboardingNames, render_template

ALLOWED = [
    re.compile(line, re.IGNORECASE)
    for line in (Path(__file__).parents[2] / "docker/egress-proxy/allowlist")
    .read_text(encoding="utf-8")
    .splitlines()
]
REGIONS = ("us-east-1", "eu-central-1", "me-south-1", "ap-southeast-2", "us-gov-west-1")
# where the name in a permission is not the name of the client
CLIENTS = {
    "cloudwatch": "cloudwatch",
    "elasticfilesystem": "efs",
    "elasticloadbalancing": "elbv2",
    "servicequotas": "service-quotas",
    "tag": "resourcegroupstaggingapi",
}


def is_allowed(host: str) -> bool:
    return any(line.search(host) for line in ALLOWED)


def hosts_of(service: str) -> set[str]:
    """Where the AWS library sends calls to a service, in some regions."""
    session = boto3.session.Session(aws_access_key_id="x", aws_secret_access_key="x")
    addresses = (
        session.client(CLIENTS.get(service, service), region_name=region).meta.endpoint_url
        for region in REGIONS[:4]
    )
    return {address.removeprefix("https://") for address in addresses}


def services_of_the_role() -> set[str]:
    policy = json.loads(render_template())["Resources"]["DeployBoundary"]["Properties"]
    found: set[str] = set()
    for statement in policy["PolicyDocument"]["Statement"]:
        if statement["Effect"] == "Allow":
            actions = statement["Action"]
            actions = [actions] if isinstance(actions, str) else actions
            found |= {action.partition(":")[0] for action in actions}
    return found


def test_every_service_of_the_role_is_reached() -> None:
    services = services_of_the_role()
    assert {"ecs", "rds", "cloudfront", "iam"} <= services
    for service in services - {"s3"}:
        for host in hosts_of(service):
            assert is_allowed(host), f"{service} is at {host}"
    # and what the runner asks for itself: who it is, its key for orders, its own address
    for host in hosts_of("sts") | hosts_of("kms") | {"checkip.amazonaws.com"}:
        assert is_allowed(host), host


def test_the_list_names_no_service_that_the_role_does_not_use() -> None:
    known = {
        host.removeprefix(f"{part}.").partition(".")[0] if part == "api" else host.partition(".")[0]
        for service in (services_of_the_role() | {"sts", "kms"}) - {"s3"}
        for host in hosts_of(service)
        for part in [host.partition(".")[0]]
    } | {"checkip"}
    listed: set[str] = set()
    for line in ALLOWED:
        head = line.pattern.removeprefix("^")
        if head.startswith(("cloudpilot-", "cp-")):
            continue
        names = re.match(r"\(([^)]*)\)", head)
        listed |= set((names[1] if names else head.partition(r"\.")[0]).split("|"))
    assert {name.removeprefix(r"api\.") for name in listed} == known


def test_buckets_are_those_of_connected_accounts_and_our_own() -> None:
    names = OnboardingNames("111122223333", "0b8f7f0e")
    for bucket in (
        names.state_bucket,
        names.sites_bucket,
        "cloudpilot-platform-seals-111122223333",
        "cp-0b8f7f0e-files",  # of an application
    ):
        for host in (f"{bucket}.s3.eu-central-1.amazonaws.com", f"{bucket}.s3.amazonaws.com"):
            assert is_allowed(host), host


@pytest.mark.parametrize(
    "host",
    [
        "example.com",
        "sts.amazonaws.com.example.com",
        "evil-sts.amazonaws.com",
        # anybody can have one of these: a machine, a load balancer, an API, a function, a bucket
        "ec2-203-0-113-7.eu-central-1.compute.amazonaws.com",
        "ec2-203-0-113-7.compute-1.amazonaws.com",
        "somebody-1234.eu-central-1.elb.amazonaws.com",
        "abc123.execute-api.eu-central-1.amazonaws.com",
        "somebody.s3.eu-central-1.amazonaws.com",
        "cloudpilot-state-1.somebody.s3.eu-central-1.amazonaws.com",
        "s3.eu-central-1.amazonaws.com",
        "111122223333.dkr.ecr.eu-central-1.amazonaws.com",
        # services with a use for whoever took the runner over, and none for the runner
        "lambda.eu-central-1.amazonaws.com",
        "ssm.eu-central-1.amazonaws.com",
        "sqs.eu-central-1.amazonaws.com",
        "sts.eu-central-1.amazonaws.com.cn",
        "",
    ],
)
def test_nothing_else_is_reached(host: str) -> None:
    assert not is_allowed(host)
