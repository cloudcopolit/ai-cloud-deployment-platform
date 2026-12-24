"""The deterministic Architect: archetype fit, real prices, different plans for different repos."""

from __future__ import annotations

import json
import re
import uuid

import pytest
from cloudpilot_ai.architecture import design_architecture, propose_architecture
from cloudpilot_ai.architecture.presets import FARGATE_SIZES, PRESETS, Shape, estimate, total
from cloudpilot_ai.architecture.pricing import HOURS_PER_MONTH, load_prices
from cloudpilot_ai.contracts import (
    AnalysisReport,
    ArchitecturePlan,
    ComponentType,
    WorkloadProfile,
)
from cloudpilot_ai.deployment.stack_inputs import containers

from tests import fixture_repos as repos
from tests.test_analysis_golden import analyze

ANALYSIS_ID = uuid.UUID(int=42)

NODE_PG = {
    "package.json": '{"name":"orders-api","scripts":{"start":"node server.js"},'
    '"dependencies":{"express":"4.21.0","pg":"8.13.0"}}',
    "server.js": 'const app = require("express")();\napp.get("/healthz", (q, r) => r.send("ok"));\n'
    "app.listen(process.env.PORT || 3000);\n",
    "Dockerfile": 'FROM node:22-alpine\nCOPY . .\nEXPOSE 3000\nCMD ["node","server.js"]\n',
}

FASTAPI_REDIS = repos.FASTAPI_POSTGRES | {
    "requirements.txt": repos.FASTAPI_POSTGRES["requirements.txt"] + "redis==5.0.8\n"
}


def plan_for(files: dict[str, str]) -> tuple[AnalysisReport, ArchitecturePlan]:
    report = analyze(files)
    return report, design_architecture(report, source_analysis_id=ANALYSIS_ID)


def component(plan: ArchitecturePlan, type_: ComponentType):
    [found] = [c for c in plan.components if c.type == type_]
    return found


def test_price_table_is_the_generated_aws_one() -> None:
    table = load_prices("us-east-1")
    assert table.source.startswith("AWS Price List")
    assert table.pricing_as_of[:4].isdigit()
    for key in ("fargate_vcpu_hour", "alb_hour", "rds_postgres_t4g_micro_hour", "public_ipv4_hour"):
        assert table[key].usd > 0
        assert table[key].sku


def test_fastapi_postgres_gets_an_automated_plan_priced_from_the_table() -> None:
    _, plan = plan_for(repos.FASTAPI_POSTGRES)
    assert (plan.archetype, plan.automated) == ("web-app", True)
    app = component(plan, ComponentType.ECS_SERVICE)
    assert app.config["container_port"] == 8000
    assert app.config["health_path"] == "/health"
    assert (app.config["cpu"], app.config["memory"]) == (256, 512)
    assert "JWT_SECRET" in app.config["env_names"]  # needed by the app, supplied by the user
    assert "DATABASE_URL" not in app.config["env_names"]  # provided by the deployment
    database = component(plan, ComponentType.RDS)
    assert (database.config["engine"], database.config["instance_class"]) == (
        "postgres",
        "db.t4g.micro",
    )

    table = load_prices("us-east-1")
    assert plan.cost.pricing_as_of == table.pricing_as_of
    by_id = {line.component_id: line.monthly_usd for line in plan.cost.lines}
    expected_db = (
        table["rds_postgres_t4g_micro_single_hour"].usd * HOURS_PER_MONTH
        + table["rds_gp3_gb_month"].usd * 20
    )
    assert by_id["db"] == pytest.approx(expected_db, abs=0.011)
    assert plan.cost.monthly_total == pytest.approx(sum(by_id.values()), abs=0.01)
    assert plan.security.encryption_in_transit
    assert {r.code for r in plan.risks} == {"SINGLE_TASK", "NO_DB_BACKUPS"}


def test_an_app_without_a_database_or_a_dockerfile_is_automated() -> None:
    files = {k: v for k, v in NODE_PG.items() if k != "Dockerfile"}
    files["package.json"] = files["package.json"].replace(',"pg":"8.13.0"', "")
    report, plan = plan_for(files)
    assert report.recommendation is not None
    assert report.recommendation.automated_by_cloudpilot
    assert plan.automated
    assert not [c for c in plan.components if c.type == ComponentType.RDS]
    assert component(plan, ComponentType.ECR).config["dockerfile"] == "generated"


def test_mysql_gets_a_mysql_database() -> None:
    files = {**NODE_PG, "package.json": NODE_PG["package.json"].replace('"pg"', '"mysql2"')}
    _, plan = plan_for(files)
    assert plan.automated
    assert component(plan, ComponentType.RDS).config["engine"] == "mysql"


def test_every_preset_is_a_real_fargate_size_and_fits_its_budget() -> None:
    for region in ("us-east-1", "eu-west-1", "eu-central-1", "me-central-1", "ap-southeast-1"):
        prices = load_prices(region)
        costs = []
        for preset in PRESETS.values():
            assert preset.memory in FARGATE_SIZES[preset.cpu]
            assert preset.min_tasks <= preset.max_tasks
            for engine in (None, "postgres", "mysql"):
                shape = Shape(engine=engine)
                assert total(estimate(preset, shape, prices)) < preset.monthly_budget_usd
            costs.append(total(estimate(preset, Shape(engine="postgres"), prices)))
        assert costs == sorted(costs)


def test_different_repositories_get_different_plans() -> None:
    _, py = plan_for(repos.FASTAPI_POSTGRES)
    _, node = plan_for(NODE_PG)
    a, b = component(py, ComponentType.ECS_SERVICE), component(node, ComponentType.ECS_SERVICE)
    assert node.automated
    assert (a.config["container_port"], a.config["health_path"]) == (8000, "/health")
    assert (b.config["container_port"], b.config["health_path"]) == (3000, "/healthz")
    assert a.id != b.id


def test_a_home_page_nobody_promised_may_be_missing() -> None:
    api = {k: v.replace("/health", "/orders") for k, v in repos.FASTAPI_POSTGRES.items()}
    _, guessed = plan_for(api)
    _, known = plan_for(repos.FASTAPI_POSTGRES)
    first, second = containers(guessed), containers(known)
    assert [(c["health_path"], c["health_known"]) for c in first.values()] == [("/", False)]
    assert [(c["health_path"], c["health_known"]) for c in second.values()] == [("/health", True)]


def test_the_same_report_always_gives_the_same_plan() -> None:
    report = analyze(repos.FASTAPI_POSTGRES)
    first = design_architecture(report, source_analysis_id=ANALYSIS_ID)
    second = design_architecture(report, source_analysis_id=ANALYSIS_ID)
    assert first == second


@pytest.mark.parametrize(
    ("files", "reason"),
    [
        (repos.EXPRESS_MONGO, "other data stores are not automated yet: mongodb"),
        (repos.MONOREPO_KAFKA, "other data stores are not automated yet: kafka"),
    ],
)
def test_reports_outside_the_archetype_fall_back_and_say_why(
    files: dict[str, str], reason: str
) -> None:
    _, plan = plan_for(files)
    assert not plan.automated
    assert plan.archetype is None
    note = plan.risks[0]
    assert note.code == "NOT_AUTOMATED"
    assert reason in note.message


def test_redis_becomes_a_cache() -> None:
    _, plan = plan_for(FASTAPI_REDIS)
    assert plan.automated
    cache = component(plan, ComponentType.ELASTICACHE)
    assert cache.config == {"engine": "valkey", "node_type": "cache.t4g.micro", "standby": False}
    line = next(x for x in plan.cost.lines if x.component_id == "cache")
    price = load_prices("us-east-1")["elasticache_valkey_t4g_micro_hour"].usd
    assert line.monthly_usd == pytest.approx(price * HOURS_PER_MONTH, abs=0.01)


def test_a_static_site_needs_no_server() -> None:
    _, plan = plan_for(repos.STATIC_SITE)
    assert plan.automated
    assert {c.type for c in plan.components} == {
        ComponentType.CLOUDFRONT,
        ComponentType.S3,
    }
    assert plan.cost.monthly_total < 1


SPA_API_WORKER = {
    "frontend/package.json": '{"name":"web","scripts":{"build":"vite build"},'
    '"dependencies":{"react":"18.3.1"},"devDependencies":{"vite":"5.4.0"}}',
    "frontend/package-lock.json": "{}",
    "frontend/index.html": "<html></html>",
    "backend/requirements.txt": "fastapi==0.115.0\nuvicorn==0.30.0\ncelery==5.4.0\nredis==5.0.8\n",
    "backend/main.py": "from fastapi import FastAPI\napp = FastAPI()\n"
    '@app.get("/api/items")\ndef items(): return []\n',
    "backend/Procfile": "web: uvicorn main:app --port $PORT\nworker: celery -A tasks worker\n"
    "release: python migrate.py\n",
}


def test_a_site_its_api_and_a_worker_share_one_address() -> None:
    _, plan = plan_for(SPA_API_WORKER)
    assert plan.automated
    assert component(plan, ComponentType.S3).serves_service == "web"
    services = {c.id: c.config for c in plan.components if c.type == ComponentType.ECS_SERVICE}
    api, worker = services["backend"], services["worker"]
    assert (api["path"], api["strip_path"]) == ("/api", False)  # its routes start with /api
    assert (worker["path"], worker["container_port"]) == (None, None)
    assert worker["command"] == "celery -A tasks worker"
    assert worker["image_of"] == "backend"
    assert worker["release_command"] is None  # the release command runs once
    assert any("BACKEND_URL" in a.statement for a in plan.assumptions)


TWO_SERVICES = {
    f"{name}/{file}": text.replace("orders-api", name)
    for name in ("shop", "stock")
    for file, text in NODE_PG.items()
}


def test_a_service_that_does_not_know_its_path_never_sees_it() -> None:
    _, plan = plan_for(TWO_SERVICES)
    paths = {
        c.id: (c.config["path"], c.config["strip_path"])
        for c in plan.components
        if c.type == ComponentType.ECS_SERVICE
    }
    assert paths == {"shop": ("/", False), "stock": ("/api", True)}


def test_names_are_valid_in_aws_and_never_collide() -> None:
    long = "the-name-of-this-service-is-very-long"
    files = {
        f"{name}/{file}": text
        for name in (f"{long}-a", f"{long}-b", "db", "9lives")
        for file, text in NODE_PG.items()
        if file != "package.json"
    }
    _, plan = plan_for(files)
    names = [c.id for c in plan.components if c.type == ComponentType.ECS_SERVICE]
    assert len(set(names)) == 4
    assert all(re.fullmatch(r"[a-z][a-z0-9-]{0,18}[a-z0-9]", name) for name in names)
    assert "app-db" in names


def test_a_region_without_a_price_table_is_not_automated() -> None:
    report = analyze(repos.FASTAPI_POSTGRES)
    plan = design_architecture(report, source_analysis_id=ANALYSIS_ID, region="sa-east-1")
    assert not plan.automated
    assert "no price table for sa-east-1" in plan.risks[0].message


def test_v1_0_plans_stored_before_the_upgrade_still_load() -> None:
    _, plan = plan_for(repos.FASTAPI_POSTGRES)
    stored = plan.model_dump(mode="json", exclude={"archetype", "automated"}) | {
        "schema_version": "1.0"
    }
    # stored as JSON and read back the way the backend reads it
    loaded = ArchitecturePlan.model_validate_json(json.dumps(stored))
    assert (loaded.automated, loaded.archetype) == (False, None)


def test_a_described_load_does_not_change_what_can_be_deployed() -> None:
    """The product proposes the deployable design with or without a workload profile."""
    report = analyze(repos.FASTAPI_POSTGRES)
    plans = [
        propose_architecture(
            report,
            source_analysis_id=ANALYSIS_ID,
            workload_profile=WorkloadProfile(expected_users=users, region="eu-west-1"),
        )
        for users in (500, 20_000_000)
    ]
    for plan in plans:
        assert (plan.archetype, plan.automated, plan.region) == ("web-app", True, "eu-west-1")
    assert plans[0].components == plans[1].components
    assert "2 copies production starts with are enough" in plans[0].assumptions[0].statement
    assert "let production grow to" in plans[1].assumptions[0].statement


def test_a_region_without_prices_gets_a_recommendation_only() -> None:
    far = WorkloadProfile(expected_users=500, region="sa-east-1")
    plan = propose_architecture(
        analyze(repos.FASTAPI_POSTGRES), source_analysis_id=ANALYSIS_ID, workload_profile=far
    )
    assert plan.automated is False
