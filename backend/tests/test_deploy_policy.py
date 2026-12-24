"""The rules a plan must keep and its price (ADR-033), over the plans the stack really gives."""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from cloudpilot_ai.architecture.pricing import load_prices

from app.deploy import policy
from tests.deploy_world import change, plan_for

ENVIRONMENT = str(uuid.UUID(int=5))
REGION = "eu-west-1"
Plan = dict[str, Any]


def results(plan: Plan, *, private: bool = True, budget: float = 1000) -> dict[str, policy.Check]:
    checks = policy.check_plan(
        plan,
        region=REGION,
        environment_id=ENVIRONMENT,
        private=private,
        cost=policy.plan_cost(plan, load_prices(REGION)),
        monthly_budget=budget,
    )
    return {c.id: c for c in checks}


def failing(plan: Plan, **options: Any) -> list[str]:
    return [name for name, check in results(plan, **options).items() if not check.passed]


def planned(address: str, type_: str, **after: Any) -> Plan:
    tags = {"cloudpilot:environment-id": ENVIRONMENT}
    after = {"tags_all": tags, **after}
    return {
        "address": address,
        "mode": "managed",
        "type": type_,
        "change": {"actions": ["create"], "before": None, "after": after},
    }


@pytest.mark.parametrize(
    ("name", "private"),
    [
        ("private_postgres", True),
        ("public_no_database", False),
        ("public_mysql", False),
        ("site_only", False),
        ("site_api_worker", False),
        ("many_containers", False),
        ("host", False),
        ("guest", False),
    ],
)
def test_what_the_stack_plans_keeps_every_rule(name: str, private: bool) -> None:
    assert failing(plan_for(ENVIRONMENT, name), private=private) == []


def test_a_private_environment_must_have_its_access_list() -> None:
    assert failing(plan_for(ENVIRONMENT, "public_no_database"), private=True) == ["https_only"]


def _add(resource: Plan) -> Callable[[Plan], None]:
    return lambda plan: plan["resource_changes"].append(resource)


def _set(address: str, **values: Any) -> Callable[[Plan], None]:
    return lambda plan: change(plan, address)["after"].update(values)


def _actions(address: str, *actions: str) -> Callable[[Plan], None]:
    return lambda plan: change(plan, address).update(actions=list(actions))


def _http(plan: Plan) -> None:
    cdn = change(plan, "aws_cloudfront_distribution")["after"]
    cdn["default_cache_behavior"][0]["viewer_protocol_policy"] = "allow-all"


WILD = json.dumps({"Statement": [{"Action": "s3:*", "Resource": "arn:aws:s3:::x"}]})
EVERYWHERE = json.dumps({"Statement": {"Action": ["s3:GetObject"], "Resource": "*"}})


@pytest.mark.parametrize(
    ("mutate", "rule"),
    [
        (_add(planned("aws_instance.x", "aws_instance")), "allowed_resource_types"),
        (_set('ingress_rule.task_from_edge["3000"]', cidr_ipv4="0.0.0.0/0"), "no_open_ingress"),
        (_set('ingress_rule.task_from_edge["3000"]', cidr_ipv6="::/0"), "no_open_ingress"),
        (_set('ingress_rule.task_from_edge["3000"]', prefix_list_id="pl-1"), "no_open_ingress"),
        (_set("aws_security_group.task", ingress=[{"from_port": 22}]), "no_open_ingress"),
        (_set("aws_lb.this", internal=False), "https_only"),
        (_http, "https_only"),
        (_actions("aws_db_instance", "delete", "create"), "data_is_kept"),
        (_actions("aws_cloudfront_distribution", "delete"), "data_is_kept"),
        (_set("aws_db_instance", publicly_accessible=True), "database_is_private"),
        (_set("aws_db_instance", storage_encrypted=False), "database_is_private"),
        (
            _add(
                planned("x.cache", "aws_elasticache_replication_group", node_type="cache.t4g.micro")
            ),
            "database_is_private",
        ),
        (_add(planned("x.wild", "aws_iam_role_policy", policy=WILD)), "no_iam_wildcards"),
        (_add(planned("x.all", "aws_iam_role_policy", policy=EVERYWHERE)), "no_iam_wildcards"),
        (_set("aws_vpc.this", tags_all={}), "environment_tag"),
        (lambda plan: plan["variables"]["region"].update(value="us-east-1"), "region"),
    ],
)
def test_each_rule_catches_its_violation(mutate: Callable[[Plan], None], rule: str) -> None:
    plan = plan_for(ENVIRONMENT)
    mutate(plan)
    assert failing(plan) == [rule]


def test_the_budget_is_the_customers() -> None:
    plan = plan_for(ENVIRONMENT)
    assert failing(plan, budget=20) == ["monthly_budget"]


def test_what_has_no_price_cannot_be_inside_a_budget() -> None:
    plan = plan_for(ENVIRONMENT)
    change(plan, "aws_db_instance")["after"]["instance_class"] = "db.r9g.huge"
    check = results(plan)["monthly_budget"]
    assert not check.passed
    assert "db.r9g.huge is not in the price list" in check.message


def test_the_price_follows_the_price_list() -> None:
    prices = load_prices(REGION)
    cost = policy.plan_cost(plan_for(ENVIRONMENT), prices)
    items = {line["item"]: line["monthly_usd"] for line in cost["lines"]}
    database = (
        prices["rds_postgres_t4g_small_multi_hour"].usd * 730
        + 20 * prices["rds_gp3_multi_az_gb_month"].usd
    )
    assert items["Database"] == pytest.approx(database, abs=0.01)
    addresses = 2 * prices["public_ipv4_hour"].usd * 730  # two tasks
    assert items["Public IPv4 addresses"] == pytest.approx(addresses, abs=0.01)
    assert cost["monthly_total"] == pytest.approx(sum(items.values()), abs=0.01)
    assert cost["monthly_change"] == cost["monthly_total"]  # everything is new
    assert cost["pricing_as_of"] == prices.pricing_as_of


def test_without_a_database_nothing_is_paid_for_one() -> None:
    cost = policy.plan_cost(plan_for(ENVIRONMENT, "public_no_database"), load_prices(REGION))
    assert "Database" not in {line["item"] for line in cost["lines"]}


def test_a_site_costs_next_to_nothing() -> None:
    cost = policy.plan_cost(plan_for(ENVIRONMENT, "site_only"), load_prices(REGION))
    assert cost["monthly_total"] < 1


def test_every_service_and_the_cache_have_their_own_line() -> None:
    prices = load_prices(REGION)
    plan = plan_for(ENVIRONMENT, "site_api_worker")
    plan["variables"]["services"]["value"]["api"]["min_tasks"] = 2
    lines = {x["item"]: x["monthly_usd"] for x in policy.plan_cost(plan, prices)["lines"]}
    assert lines["Service api"] == pytest.approx(2 * lines["Service worker"], abs=0.02)
    assert lines["Cache"] == pytest.approx(
        prices["elasticache_valkey_t4g_micro_hour"].usd * 730, abs=0.01
    )
    addresses = 5 * prices["public_ipv4_hour"].usd * 730
    assert lines["Public IPv4 addresses"] == pytest.approx(addresses, abs=0.01)


def test_every_path_of_a_private_environment_checks_the_address() -> None:
    plan = plan_for(ENVIRONMENT, "site_api_worker")
    check = results(plan, private=True)["https_only"]
    assert not check.passed
    assert "/api/admin" in check.message  # its behaviour has no function


def test_an_update_shows_what_it_changes() -> None:
    """The second deployment of an environment: only the database gets larger."""
    plan = plan_for(ENVIRONMENT)
    for resource in plan["resource_changes"]:
        same = resource["change"]
        same["before"], same["actions"] = json.loads(json.dumps(same["after"])), ["no-op"]
    database = change(plan, "aws_db_instance")
    database["actions"] = ["update"]
    database["after"]["allocated_storage"] = 120
    summary = policy.summarize(plan)
    assert (summary.add, summary.change, summary.destroy) == (0, 1, 0)
    assert [r["action"] for r in summary.resources] == ["update"]
    cost = policy.plan_cost(plan, load_prices(REGION))
    extra = 100 * load_prices(REGION)["rds_gp3_multi_az_gb_month"].usd
    assert cost["monthly_change"] == pytest.approx(extra, abs=0.02)


def test_a_replacement_is_counted_as_what_it_is() -> None:
    plan = plan_for(ENVIRONMENT)
    _actions("aws_ecs_task_definition", "delete", "create")(plan)
    change(plan, "aws_ecs_task_definition")["replace_paths"] = [["container_definitions"], ["cpu"]]
    summary = policy.summarize(plan)
    assert (summary.change, summary.replace, summary.destroy) == (0, 1, 0)
    assert summary.add == len(plan["resource_changes"]) - 1
    [row] = [r for r in summary.resources if r["action"] == "replace"]
    assert row["because"] == ["container_definitions", "cpu"]  # names, never values


def test_a_plan_says_what_the_internet_reaches() -> None:
    def exposed(plan: Plan) -> list[str]:
        return [r["type"] for r in policy.summarize(plan).resources if r["exposed"]]

    plan = plan_for(ENVIRONMENT)
    listed = plan["variables"]["allowed_cidrs"]
    listed["value"] = []
    assert exposed(plan) == ["aws_cloudfront_distribution"]
    listed["value"] = ["203.0.113.7/32"]
    assert exposed(plan) == []
    listed["value"] = []
    _actions("aws_cloudfront_distribution", "delete")(plan)
    assert exposed(plan) == []
