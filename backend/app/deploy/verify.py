"""After a rollout: check real HTTP health from outside. After destroy: prove nothing tagged with
the environment is left (ADR-032)."""

from __future__ import annotations

import contextlib
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any

import boto3
import httpx
from botocore.exceptions import ClientError

from app.deploy.aws import client

TAG_KEY = "cloudpilot:environment-id"
# Kept on purpose when an environment is destroyed: the final database snapshot the customer asked
# for, and the certificate of their domain (free, and usable by the next deployment).
KEPT_KINDS = (":snapshot:", ":acm:")


@dataclass
class HealthResult:
    passed: bool
    url: str
    attempts: int
    status_code: int | None = None
    latency_ms: int | None = None
    body_excerpt: str | None = None
    error: str | None = None
    log: list[str] = field(default_factory=list)

    def json(self) -> dict[str, Any]:
        return asdict(self)


def http_health(
    url: str,
    *,
    known: bool = True,
    timeout_s: int = 600,
    interval_s: float = 5,
    sleep: Callable[[float], None] = time.sleep,
    transport: httpx.BaseTransport | None = None,
) -> HealthResult:
    """GET the health URL until it answers 2xx or 3xx, like the load balancer does, or time runs
    out. A new address needs a moment to work everywhere, so early errors are retried.

    ``known`` is False when nobody told us a health route: an API without a home page says 404 at
    "/" and works all the same, so only errors of the server (5xx) are wrong."""
    wrong_from = 400 if known else 500
    result = HealthResult(passed=False, url=url, attempts=0)
    deadline = time.monotonic() + timeout_s
    with httpx.Client(timeout=10, follow_redirects=False, transport=transport) as http:
        while True:
            result.attempts += 1
            started = time.monotonic()
            try:
                response = http.get(url)
                result.status_code = response.status_code
                result.latency_ms = int((time.monotonic() - started) * 1000)
                result.body_excerpt = response.text[:300]
                result.error = None
                result.log.append(
                    f"#{result.attempts} HTTP {response.status_code} in {result.latency_ms} ms"
                )
                if 200 <= response.status_code < wrong_from:
                    result.passed = True
                    return result
            except httpx.HTTPError as exc:
                result.error = type(exc).__name__
                result.log.append(f"#{result.attempts} {type(exc).__name__}")
            if time.monotonic() + interval_s > deadline:
                result.log = result.log[-20:]
                return result
            sleep(interval_s)


@dataclass
class CleanCheck:
    clean: bool
    remaining: list[str]  # still exist, confirmed with the owning service
    indexed_but_gone: list[str]  # listed by the tagging index, but deleted / stopped
    kept: list[str]  # stay on purpose: final snapshot, certificate
    deleted_task_definitions: int
    attempts: int

    def json(self) -> dict[str, Any]:
        return asdict(self)


# EC2 resource type in the ARN -> (describe call, id parameter, result key)
_EC2_DESCRIBE = {
    "vpc": ("describe_vpcs", "VpcIds", "Vpcs"),
    "subnet": ("describe_subnets", "SubnetIds", "Subnets"),
    "security-group": ("describe_security_groups", "GroupIds", "SecurityGroups"),
    "security-group-rule": (
        "describe_security_group_rules",
        "SecurityGroupRuleIds",
        "SecurityGroupRules",
    ),
    "internet-gateway": ("describe_internet_gateways", "InternetGatewayIds", "InternetGateways"),
    "route-table": ("describe_route_tables", "RouteTableIds", "RouteTables"),
    "vpc-endpoint": ("describe_vpc_endpoints", "VpcEndpointIds", "VpcEndpoints"),
    "elastic-ip": ("describe_addresses", "AllocationIds", "Addresses"),
}
# ELBv2 ARN part -> (describe call, ARN parameter, result key)
_ELB_DESCRIBE = {
    ":loadbalancer/": ("describe_load_balancers", "LoadBalancerArns", "LoadBalancers"),
    ":targetgroup/": ("describe_target_groups", "TargetGroupArns", "TargetGroups"),
    ":listener/": ("describe_listeners", "ListenerArns", "Listeners"),
}
# RDS ARN part -> (describe call, name parameter)
_RDS_DESCRIBE = {
    ":db:": ("describe_db_instances", "DBInstanceIdentifier"),
    ":subgrp:": ("describe_db_subnet_groups", "DBSubnetGroupName"),
    ":pg:": ("describe_db_parameter_groups", "DBParameterGroupName"),
}
# ElastiCache ARN part -> (describe call, name parameter)
_CACHE_DESCRIBE = {
    ":replicationgroup:": ("describe_replication_groups", "ReplicationGroupId"),
    ":cluster:": ("describe_cache_clusters", "CacheClusterId"),
    ":subnetgroup:": ("describe_cache_subnet_groups", "CacheSubnetGroupName"),
}


def _not_found(exc: ClientError) -> bool:
    code = exc.response.get("Error", {}).get("Code", "")
    return (
        "NotFound" in code
        or code.startswith("NoSuch")
        or code in {"ResourceNotFoundException", "EntityNotFound"}
    )


def _live(arn: str, session: boto3.session.Session) -> bool:
    """The tagging index lags behind deletions (minutes to hours); ask the owning service whether
    a listed ARN still exists. Only a not-found answer counts as gone: any other error (for
    example access denied) keeps the resource listed as remaining."""
    try:
        if ":ecs:" in arn and ":task/" in arn:
            cluster = arn.split(":task/")[1].split("/")[0]
            tasks = client(session, "ecs").describe_tasks(cluster=cluster, tasks=[arn])["tasks"]
            return any(t.get("lastStatus") != "STOPPED" for t in tasks)
        if ":ecs:" in arn and ":task-definition/" in arn:
            defs = client(session, "ecs").describe_task_definition(taskDefinition=arn)
            return defs["taskDefinition"].get("status") not in {"DELETE_IN_PROGRESS"}
        if ":ecs:" in arn and ":service/" in arn:
            cluster = arn.split(":service/")[1].split("/")[0]
            ecs = client(session, "ecs")
            services = ecs.describe_services(cluster=cluster, services=[arn])["services"]
            return any(s.get("status") != "INACTIVE" for s in services)
        if ":ecs:" in arn and ":cluster/" in arn:
            clusters = client(session, "ecs").describe_clusters(clusters=[arn])["clusters"]
            return any(c.get("status") != "INACTIVE" for c in clusters)
        if ":ec2:" in arn:
            kind, _, resource_id = arn.split(":")[-1].partition("/")
            if kind in _EC2_DESCRIBE:
                call, param, key = _EC2_DESCRIBE[kind]
                found = getattr(client(session, "ec2"), call)(**{param: [resource_id]})[key]
                return bool(found)
        if ":natgateway/" in arn:
            gateways = client(session, "ec2").describe_nat_gateways(
                NatGatewayIds=[arn.rsplit("/", 1)[1]]
            )["NatGateways"]
            return any(g["State"] != "deleted" for g in gateways)  # listed for an hour after that
        if ":elasticfilesystem:" in arn:
            files, name = client(session, "efs"), arn.rsplit("/", 1)[1]
            if ":access-point/" in arn:
                files.describe_access_points(AccessPointId=name)
            else:
                files.describe_file_systems(FileSystemId=name)
            return True
        if ":servicediscovery:" in arn:
            client(session, "servicediscovery").get_namespace(Id=arn.rsplit("/", 1)[1])
            return True
        if arn.startswith("arn:aws:s3:::"):
            client(session, "s3").get_bucket_location(Bucket=arn.removeprefix("arn:aws:s3:::"))
            return True
        if ":elasticloadbalancing:" in arn:
            for part, (call, param, key) in _ELB_DESCRIBE.items():
                if part in arn:
                    elb = client(session, "elbv2")
                    return bool(getattr(elb, call)(**{param: [arn]})[key])
        if ":iam::" in arn and ":role/" in arn:
            client(session, "iam").get_role(RoleName=arn.rsplit("/", 1)[1])
            return True
        if ":secretsmanager:" in arn:
            info = client(session, "secretsmanager").describe_secret(SecretId=arn)
            return "DeletedDate" not in info
        for service, calls in (("rds", _RDS_DESCRIBE), ("elasticache", _CACHE_DESCRIBE)):
            for part, (call, param) in calls.items():
                if f":{service}:" in arn and part in arn:
                    getattr(client(session, service), call)(**{param: arn.split(part)[1]})
                    return True
        if ":cloudfront::" in arn:
            cdn, resource_id = client(session, "cloudfront"), arn.rsplit("/", 1)[1]
            if ":distribution/" in arn:
                cdn.get_distribution(Id=resource_id)
            else:
                cdn.get_vpc_origin(Id=resource_id)
            return True
        if ":logs:" in arn:
            name = arn.split(":log-group:")[1].rstrip(":*")
            groups = client(session, "logs").describe_log_groups(logGroupNamePrefix=name)[
                "logGroups"
            ]
            return any(g["logGroupName"] == name for g in groups)
    except ClientError as exc:
        return not _not_found(exc)
    return True  # a type with no check: trust the index


def delete_task_definitions(session: boto3.session.Session, prefix: str) -> int:
    """ECS keeps every revision, still tagged, until it is deleted. ``prefix`` starts the name of
    each of the environment's families."""
    ecs = client(session, "ecs")
    arns = []
    for status in ("ACTIVE", "INACTIVE"):
        families = ecs.list_task_definition_families(familyPrefix=prefix, status=status)
        for family in families.get("families", []):
            listed = ecs.list_task_definitions(familyPrefix=family, status=status)
            arns += listed.get("taskDefinitionArns", [])
    for i in range(0, len(arns), 10):
        batch = arns[i : i + 10]
        for arn in batch:
            with contextlib.suppress(ClientError):  # already INACTIVE
                ecs.deregister_task_definition(taskDefinition=arn)
        ecs.delete_task_definitions(taskDefinitions=batch)
    return len(arns)


def tagged_resources(session: boto3.session.Session, environment_id: str) -> list[str]:
    """ARNs with the environment's tag, in its region and in us-east-1, where AWS lists the
    global services such as CloudFront."""
    arns: set[str] = set()
    for region in {session.region_name, "us-east-1"}:
        tagging = client(session, "resourcegroupstaggingapi", region)
        token = ""
        while True:
            page = tagging.get_resources(
                TagFilters=[{"Key": TAG_KEY, "Values": [environment_id]}],
                ResourcesPerPage=100,
                **({"PaginationToken": token} if token else {}),
            )
            arns |= {r["ResourceARN"] for r in page.get("ResourceTagMappingList", [])}
            token = page.get("PaginationToken") or ""
            if not token:
                break
    return sorted(arns)


def verify_destroyed(
    session: boto3.session.Session,
    environment_id: str,
    *,
    name_prefix: str,
    timeout_s: int = 600,
    interval_s: float = 20,
    sleep: Callable[[float], None] = time.sleep,
) -> CleanCheck:
    deleted = delete_task_definitions(session, f"{name_prefix}-")
    deadline = time.monotonic() + timeout_s
    attempts = 0
    while True:
        attempts += 1
        indexed = tagged_resources(session, environment_id)
        kept = [arn for arn in indexed if any(kind in arn for kind in KEPT_KINDS)]
        remaining = [arn for arn in indexed if arn not in kept and _live(arn, session)]
        if not remaining or time.monotonic() + interval_s > deadline:
            gone = [arn for arn in indexed if arn not in remaining and arn not in kept]
            return CleanCheck(not remaining, remaining, gone, kept, deleted, attempts)
        sleep(interval_s)
