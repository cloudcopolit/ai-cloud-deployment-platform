"""Plan policy checks and cost, in plain code over `tofu show -json` (ADR-033).

A plan that breaks a rule is BLOCKED: it cannot be approved or applied. The checks read the plan
OpenTofu produced, not our own intentions, so a mistake in a module is caught as well.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from typing import Any

from cloudpilot_ai.architecture.presets import (
    ALARM_USD,
    BUCKET_GB,
    FOLDER_GB,
    LOG_GB_PER_MONTH,
    NLB_AVERAGE_LCU,
    cache_price_key,
    database_price_key,
)
from cloudpilot_ai.architecture.pricing import HOURS_PER_MONTH, PriceTable
from cloudpilot_ai.words import counted

ENVIRONMENT_TAG = "cloudpilot:environment-id"
# The only resource types the web-app stack may create.
ALLOWED_TYPES = frozenset(
    {
        "aws_vpc",
        "aws_internet_gateway",
        "aws_subnet",
        "aws_route_table",
        "aws_route",
        "aws_route_table_association",
        "aws_security_group",
        "aws_vpc_security_group_ingress_rule",
        "aws_vpc_security_group_egress_rule",
        "aws_lb",
        "aws_lb_target_group",
        "aws_lb_listener",
        "aws_cloudfront_vpc_origin",
        "aws_cloudfront_function",
        "aws_cloudfront_origin_access_control",
        "aws_cloudfront_distribution",
        "aws_elasticache_subnet_group",
        "aws_elasticache_replication_group",
        "aws_db_subnet_group",
        "aws_db_parameter_group",
        "aws_db_instance",
        "aws_secretsmanager_secret",
        "aws_secretsmanager_secret_version",
        "aws_cloudwatch_log_group",
        "aws_cloudwatch_metric_alarm",
        "aws_sns_topic",
        "aws_sns_topic_subscription",
        "aws_iam_role",
        "aws_iam_role_policy",
        "aws_iam_role_policy_attachment",
        "aws_ecs_cluster",
        "aws_ecs_task_definition",
        "aws_ecs_service",
        "aws_appautoscaling_target",
        "aws_appautoscaling_policy",
        "random_password",
        "random_id",
        # an application of many containers
        "aws_eip",
        "aws_nat_gateway",
        "aws_vpc_endpoint",
        "aws_service_discovery_http_namespace",
        "aws_efs_file_system",
        "aws_efs_backup_policy",
        "aws_efs_mount_target",
        "aws_efs_access_point",
        "aws_s3_bucket",
        "aws_s3_bucket_policy",
        "aws_s3_bucket_public_access_block",
        "aws_s3_bucket_server_side_encryption_configuration",
        "aws_s3_bucket_ownership_controls",
        "aws_s3_bucket_cors_configuration",
    }
)
UNTAGGABLE = frozenset(
    {
        "aws_route",
        "aws_route_table_association",
        "aws_sns_topic_subscription",
        "aws_lb_listener",  # tagged, but tags are optional in older ELB APIs
        "aws_cloudfront_function",
        "aws_cloudfront_origin_access_control",
        "aws_secretsmanager_secret_version",
        "aws_iam_role_policy",
        "aws_iam_role_policy_attachment",
        "aws_appautoscaling_policy",
        "random_password",
        "random_id",
        "aws_vpc_security_group_egress_rule",
        "aws_vpc_security_group_ingress_rule",
        "aws_efs_backup_policy",
        "aws_efs_mount_target",
        "aws_s3_bucket_policy",
        "aws_s3_bucket_public_access_block",
        "aws_s3_bucket_server_side_encryption_configuration",
        "aws_s3_bucket_ownership_controls",
        "aws_s3_bucket_cors_configuration",
    }
)
# Losing one of these loses data or the address customers use.
IRREPLACEABLE = frozenset(
    {"aws_db_instance", "aws_cloudfront_distribution", "aws_s3_bucket", "aws_efs_file_system"}
)
UNPRICED = "Not priced"
CLOUDFRONT_RULE = "module.network[0].aws_vpc_security_group_ingress_rule.edge_from_cloudfront[0]"


@dataclass(frozen=True)
class Check:
    id: str
    passed: bool
    message: str


@dataclass(frozen=True)
class PlanSummary:
    """``replace`` is counted on its own: the old one is deleted, whatever comes after it."""

    add: int
    change: int
    replace: int
    destroy: int
    # address, type, action; exposed: people on the internet reach it; because: the settings that
    # force a replacement, by name and never by value
    resources: list[dict[str, Any]]

    def counts(self) -> dict[str, int]:
        return {
            "add": self.add,
            "change": self.change,
            "replace": self.replace,
            "destroy": self.destroy,
        }


def _changes(plan: dict[str, Any]) -> list[dict[str, Any]]:
    return [rc for rc in plan.get("resource_changes", []) if rc.get("mode") == "managed"]


def _after(rc: dict[str, Any]) -> dict[str, Any]:
    return (rc.get("change") or {}).get("after") or {}


def _of(changes: list[dict[str, Any]], type_: str) -> Iterator[tuple[str, dict[str, Any]]]:
    return ((rc["address"], _after(rc)) for rc in changes if rc["type"] == type_)


def _because(rc: dict[str, Any]) -> list[str]:
    paths = rc["change"].get("replace_paths") or []
    return sorted({str(path[0]) for path in paths if path})


def summarize(plan: dict[str, Any]) -> PlanSummary:
    listed = ((plan.get("variables") or {}).get("allowed_cidrs") or {}).get("value")
    counts: Counter[str] = Counter()
    rows = []
    for rc in _changes(plan):
        actions = rc["change"]["actions"]
        action = "replace" if set(actions) == {"delete", "create"} else actions[0]
        if action in {"no-op", "read"}:
            continue
        counts[action] += 1
        open_to_all = rc["type"] == "aws_cloudfront_distribution" and not listed
        rows.append(
            {
                "address": rc["address"],
                "type": rc["type"],
                "action": action,
                "exposed": open_to_all and action != "delete",
                "because": _because(rc) if action == "replace" else [],
            }
        )
    return PlanSummary(
        counts["create"], counts["update"], counts["replace"], counts["delete"], rows
    )


def _listed(found: list[str]) -> str:
    return ", ".join(found[:6]) + ("…" if len(found) > 6 else "")


def _open_ingress(changes: list[dict[str, Any]]) -> list[str]:
    """Rules that admit an address range. Only security groups and CloudFront may be sources."""
    found = [
        f"{address} ({rule.get('cidr_ipv4') or rule.get('cidr_ipv6')})"
        for address, rule in _of(changes, "aws_vpc_security_group_ingress_rule")
        if rule.get("cidr_ipv4")
        or rule.get("cidr_ipv6")
        or (rule.get("prefix_list_id") and address != CLOUDFRONT_RULE)
    ]
    return found + [
        address for address, sg in _of(changes, "aws_security_group") if sg.get("ingress")
    ]


def _https_problems(changes: list[dict[str, Any]], private: bool) -> list[str]:
    problems = []
    for address, cdn in _of(changes, "aws_cloudfront_distribution"):
        paths = [("/", b) for b in cdn.get("default_cache_behavior") or [{}]]
        paths += [(b.get("path_pattern"), b) for b in cdn.get("ordered_cache_behavior") or []]
        for path, behaviour in paths:
            if behaviour.get("viewer_protocol_policy") not in {"redirect-to-https", "https-only"}:
                problems.append(f"{address} accepts plain HTTP at {path}")
            if private and not behaviour.get("function_association"):
                problems.append(f"{path} has no access list although the environment is private")
    problems += [
        f"{address} faces the internet"
        for address, balancer in _of(changes, "aws_lb")
        if balancer.get("internal") is not True
    ]
    return problems


def _iam_wildcards(changes: list[dict[str, Any]]) -> list[str]:
    found = []
    for address, policy in _of(changes, "aws_iam_role_policy"):
        document = policy.get("policy")
        statements = json.loads(document).get("Statement", []) if isinstance(document, str) else []
        for statement in statements if isinstance(statements, list) else [statements]:
            actions = statement.get("Action")
            actions = [actions] if isinstance(actions, str) else actions or []
            resources = statement.get("Resource")
            if any(a == "*" or a.endswith(":*") for a in actions) or resources in ("*", ["*"]):
                found.append(address)
    return found


def _open_buckets(changes: list[dict[str, Any]]) -> list[str]:
    """Buckets without the block of public access, and policies that let everybody in."""
    blocks = ("block_public_acls", "block_public_policy", "restrict_public_buckets")
    found = [
        address
        for address, block in _of(changes, "aws_s3_bucket_public_access_block")
        if not all(block.get(name) is True for name in blocks)
    ]
    for address, bucket in _of(changes, "aws_s3_bucket_policy"):
        text = bucket.get("policy")  # unknown before the first apply: it names the distribution
        statements = json.loads(text).get("Statement", []) if isinstance(text, str) else []
        if any(s.get("Principal") in ("*", {"AWS": "*"}) for s in statements):
            found.append(address)
    return found


def _data_problems(changes: list[dict[str, Any]]) -> list[str]:
    folders = [
        address
        for address, files in _of(changes, "aws_efs_file_system")
        if files.get("encrypted") is not True
    ]
    return [
        *folders,
        *_open_buckets(changes),
        *_open_databases(changes),
    ]


def _open_databases(changes: list[dict[str, Any]]) -> list[str]:
    return [
        address
        for address, database in _of(changes, "aws_db_instance")
        if database.get("publicly_accessible") is True or database.get("storage_encrypted") is False
    ] + [
        address
        for address, cache in _of(changes, "aws_elasticache_replication_group")
        if cache.get("at_rest_encryption_enabled") not in (True, "true")
    ]


def check_plan(
    plan: dict[str, Any],
    *,
    region: str,
    environment_id: str,
    private: bool,
    cost: dict[str, Any],
    monthly_budget: float,
) -> list[Check]:
    """Every rule, passed or not, in the order people read them."""
    everything = _changes(plan)
    changes = [rc for rc in everything if rc["change"]["actions"] not in (["no-op"], ["read"])]
    created = [rc for rc in changes if rc["change"]["actions"] != ["delete"]]

    def rule(id_: str, problems: list[str], good: str, bad: str) -> Check:
        return Check(id_, not problems, good if not problems else f"{bad}: {_listed(problems)}")

    lost = [
        rc["address"]
        for rc in changes
        if rc["type"] in IRREPLACEABLE and "delete" in rc["change"]["actions"]
    ]
    untagged = [
        rc["address"]
        for rc in created
        if rc["type"] not in UNTAGGABLE
        and (_after(rc).get("tags_all") or {}).get(ENVIRONMENT_TAG) != environment_id
    ]
    unpriced = [x["basis"] for x in cost["lines"] if x["basis"].startswith(UNPRICED)]
    region_value = (plan.get("variables", {}).get("region") or {}).get("value")
    return [
        rule(
            "allowed_resource_types",
            sorted({rc["type"] for rc in changes} - ALLOWED_TYPES),
            "Only the resource types this stack is made of.",
            "Not allowed",
        ),
        rule(
            "no_open_ingress",
            _open_ingress(created),
            "Nothing in the network accepts connections from the internet.",
            "Accepts an address range",
        ),
        rule(
            "https_only",
            _https_problems(created, private),
            "Visitors use HTTPS"
            + (" and only the listed addresses get in." if private else ", open to everyone."),
            "Problems",
        ),
        rule(
            "data_is_kept",
            lost,
            "The database and the public address stay.",
            "Would be deleted or replaced",
        ),
        rule(
            "database_is_private",
            _data_problems(created),
            "Databases, caches, folders and buckets are encrypted and closed to the internet.",
            "Not private or not encrypted",
        ),
        rule(
            "no_iam_wildcards",
            _iam_wildcards(created),
            "IAM policies name exact actions and resources.",
            "Wildcards in",
        ),
        rule(
            "environment_tag",
            untagged,
            "Every resource carries the environment's tag.",
            "Missing the tag",
        ),
        Check("region", region_value == region, f"Everything is created in {region}."),
        Check(
            "monthly_budget",
            cost["monthly_total"] <= monthly_budget and not unpriced,
            f"About ${cost['monthly_total']:.2f} a month; the budget is ${monthly_budget:.2f}."
            + (f" {'; '.join(unpriced)}." if unpriced else ""),
        ),
    ]


# ───────────────────────── cost ─────────────────────────
# what the environments in a shared network stand on
_FOUNDATION = re.compile(
    r"^(?:module\.network\[0\]\.aws_(?:vpc|subnet|internet_gateway|route_table)\."
    r"|module\.network\[0\]\.aws_security_group\.guests"
    r"|module\.balancer\[0\]\.aws_lb\.|aws_cloudfront_vpc_origin\.door)"
)


def network_stays(plan: dict[str, Any], guests: list[str]) -> Check:
    lost = [
        rc["address"]
        for rc in _changes(plan)
        if "delete" in rc["change"]["actions"] and _FOUNDATION.match(rc["address"])
    ]
    who = _listed(guests)
    return Check(
        "network_is_shared",
        not lost,
        f"The network stays for the others in it: {who}."
        if not lost
        else f"{who} live in this network, and the plan would take from it: {_listed(lost)}",
    )


def _instance(address: str) -> str:
    """app for ``module.services[0].aws_ecs_service.this["app"]``."""
    return address.rpartition('["')[2].removesuffix('"]')


def _numbers_read(alarm: dict[str, Any]) -> int:
    return sum(bool(query.get("metric")) for query in alarm.get("metric_query") or []) or 1


def _monthly(
    resources: list[dict[str, Any]], prices: PriceTable, tasks: dict[str, int], own_secret: bool
) -> list[dict[str, Any]]:
    """Monthly price of a set of planned resources with the least tasks running, itemised."""
    p, lines = prices, []

    def add(item: str, usd: float, basis: str) -> None:
        lines.append({"item": item, "monthly_usd": round(usd, 2), "basis": basis})

    by_type: dict[str, list[dict[str, Any]]] = {}
    sizes: dict[str, dict[str, Any]] = {}
    names = []
    for resource in resources:
        by_type.setdefault(resource["type"], []).append(resource["values"])
        if resource["type"] == "aws_ecs_task_definition":
            sizes[_instance(resource["address"])] = resource["values"]
        if resource["type"] == "aws_ecs_service":
            names.append(_instance(resource["address"]))

    for name in sorted(names):
        size, count = sizes.get(name, {}), tasks.get(name, 1)
        vcpu = int(size.get("cpu") or 256) / 1024 * count
        gb = int(size.get("memory") or 512) / 1024 * count
        add(
            f"Service {name}",
            (p["fargate_vcpu_hour"].usd * vcpu + p["fargate_gb_hour"].usd * gb) * HOURS_PER_MONTH,
            f"{counted(count, 'copy', 'copies')}: {vcpu:g} vCPU + {gb:g} GB, 730 h",
        )
    ways_out = len(by_type.get("aws_nat_gateway", []))
    if ways_out:
        add(
            "NAT gateway",
            ways_out * (p["nat_gateway_hour"].usd + p["public_ipv4_hour"].usd) * HOURS_PER_MONTH,
            f"One way out for every container, and its address; each GB ${p['nat_gateway_gb'].usd}",
        )
    elif names:
        addresses = sum(tasks.get(name, 1) for name in names)
        add(
            "Public IPv4 addresses",
            addresses * p["public_ipv4_hour"].usd * HOURS_PER_MONTH,
            f"{addresses} x ${p['public_ipv4_hour'].usd}/h",
        )
    for _ in by_type.get("aws_lb", []):
        add(
            "Load balancer",
            (p["nlb_hour"].usd + NLB_AVERAGE_LCU * p["nlb_lcu_hour"].usd) * HOURS_PER_MONTH,
            f"Network Load Balancer, 730 h + {NLB_AVERAGE_LCU} capacity units",
        )
    for database in by_type.get("aws_db_instance", []):
        multi = bool(database.get("multi_az"))
        kind, storage = str(database.get("instance_class")), int(database["allocated_storage"])
        key = database_price_key(str(database.get("engine")), kind, multi_az=multi)
        if key not in p.items:
            add("Database", 0.0, f"{UNPRICED}: {kind} is not in the price list of {p.region}")
            continue
        gigabyte = p["rds_gp3_multi_az_gb_month" if multi else "rds_gp3_gb_month"].usd
        add(
            "Database",
            p[key].usd * HOURS_PER_MONTH + storage * gigabyte,
            f"{kind}{' with a standby' if multi else ''}, 730 h + {storage} GB",
        )
    for cache in by_type.get("aws_elasticache_replication_group", []):
        node, nodes = str(cache.get("node_type")), int(cache.get("num_cache_clusters") or 1)
        key = cache_price_key(node)
        if key not in p.items:
            add("Cache", 0.0, f"{UNPRICED}: {node} is not in the price list of {p.region}")
            continue
        add("Cache", nodes * p[key].usd * HOURS_PER_MONTH, f"{nodes} x {node}, 730 h")
    if buckets := len(by_type.get("aws_s3_bucket", [])):
        add(
            "Buckets",
            buckets * BUCKET_GB * p["s3_standard_gb_month"].usd,
            f"{counted(buckets, 'bucket')} with {BUCKET_GB:g} GB each (assumption)",
        )
    if by_type.get("aws_efs_file_system"):
        add("Folders", FOLDER_GB * p["efs_gb_month"].usd, f"{FOLDER_GB:g} GB (assumption)")
    secrets = len(by_type.get("aws_secretsmanager_secret", [])) + own_secret
    if secrets:
        add("Secrets", secrets * p["secretsmanager_secret_month"].usd, counted(secrets, "secret"))
    if by_type.get("aws_cloudwatch_log_group"):
        add(
            "Logs",
            LOG_GB_PER_MONTH
            * (p["cloudwatch_logs_ingest_gb"].usd + p["cloudwatch_logs_storage_gb_month"].usd),
            f"{LOG_GB_PER_MONTH:g} GB a month (assumption)",
        )
    if alarms := by_type.get("aws_cloudwatch_metric_alarm"):
        numbers = sum(_numbers_read(alarm) for alarm in alarms)
        add("Alarms", numbers * ALARM_USD, f"{numbers} numbers watched x ${ALARM_USD:.2f}")
    if by_type.get("aws_cloudfront_distribution"):
        add("CloudFront", 0.0, "The first 1 TB and 10 million requests every month are free")
    return lines


def plan_cost(plan: dict[str, Any], prices: PriceTable) -> dict[str, Any]:
    """Monthly cost of the environment after this plan, and how much this plan changes it."""

    def variable(name: str) -> Any:
        return (plan.get("variables", {}).get(name) or {}).get("value")

    tasks = {n: int(s.get("min_tasks") or 1) for n, s in (variable("services") or {}).items()}
    own_secret = variable("app_secret") is not None

    def side(name: str) -> list[dict[str, Any]]:
        return [
            {"type": rc["type"], "address": rc["address"], "values": rc["change"][name]}
            for rc in _changes(plan)
            if rc["change"].get(name)
        ]

    lines = _monthly(side("after"), prices, tasks, own_secret)
    total = sum(line["monthly_usd"] for line in lines)
    had = side("before")
    before = sum(x["monthly_usd"] for x in _monthly(had, prices, tasks, own_secret)) if had else 0.0
    return {
        "currency": "USD",
        "monthly_total": round(total, 2),
        "monthly_change": round(total - before, 2),
        "lines": lines,
        "pricing_as_of": prices.pricing_as_of,
        "source": prices.source,
    }


def checks_json(checks: list[Check]) -> list[dict[str, Any]]:
    return [asdict(c) for c in checks]
