"""Every part of a design has a reason that can be checked, and the scores follow from rules."""

from __future__ import annotations

import pytest
from cloudpilot_ai.architecture.presets import PRESETS, estimate, total
from cloudpilot_ai.architecture.pricing import load_prices
from cloudpilot_ai.architecture.reasons import DesignReasons, reasons_for
from cloudpilot_ai.architecture.web_app import shape_of, with_workload
from cloudpilot_ai.contracts import (
    ArchitecturePlan,
    Component,
    ComponentType,
    WorkloadProfile,
)

from tests import fixture_repos as repos
from tests.test_architecture import FASTAPI_REDIS, NODE_PG, plan_for

PRICES = load_prices("us-east-1")
SITE = {"index.html": "<h1>hello</h1>", "style.css": "h1 { color: teal }"}


def reasons(files: dict[str, str], **answers: str) -> tuple[ArchitecturePlan, DesignReasons]:
    report, plan = plan_for(files)
    return plan, reasons_for(report, plan, PRICES, answers)


def scores(found: DesignReasons, option: str) -> dict[str, int]:
    [one] = [o for o in found.options if o.id == option]
    return {s.criterion: s.points for s in one.scores}


@pytest.mark.parametrize("files", [repos.FASTAPI_POSTGRES, FASTAPI_REDIS, NODE_PG, SITE])
def test_every_part_answers_a_requirement_and_points_at_parts_that_exist(
    files: dict[str, str],
) -> None:
    plan, found = reasons(files)
    assert found.unasked == []
    parts = {c.id for c in plan.components}
    for requirement in found.requirements:
        assert set(requirement.met_by) <= parts
        # what nothing answers says why
        assert requirement.met_by or requirement.note
    assert len({r.id for r in found.requirements}) == len(found.requirements)


def test_what_the_code_needs_names_the_file_it_was_read_from() -> None:
    _, found = reasons(FASTAPI_REDIS)
    by_id = {r.id: r for r in found.requirements}
    assert by_id["data:postgresql"].where[0].startswith("requirements.txt")
    assert by_id["data:postgresql"].met_by == ["db"]
    assert by_id["data:redis"].met_by == ["cache"]
    variables = by_id["variables"]
    assert "JWT_SECRET" in variables.statement
    assert "DATABASE_URL" not in variables.statement  # the deployment provides it
    [service] = [r for r in found.requirements if r.id.startswith("service:")]
    assert "answers HTTP on port 8000" in service.statement
    assert {"cdn", "balancer"} <= set(service.met_by)


def test_answers_and_load_are_requirements_with_their_own_origin() -> None:
    report, plan = plan_for(repos.FASTAPI_POSTGRES)
    asked = reasons_for(report, plan, PRICES, {"database_engine": "postgresql"})
    answer = next(r for r in asked.requirements if r.source == "answer")
    assert answer.statement == "database engine: postgresql"
    assert next(r for r in asked.requirements if r.id == "load").source == "default"

    load = WorkloadProfile(expected_users=50_000, availability_target=99.95)
    told = reasons_for(report, with_workload(plan, load, 100), PRICES)
    by_id = {r.id: r for r in told.requirements}
    assert by_id["load"].source == by_id["availability"].source == "workload"
    assert "50,000 users" in by_id["load"].statement
    weights = {c.id: c.weight for c in told.criteria}
    assert (weights["availability"], weights["growth"]) == (3, 3)


def test_a_part_somebody_added_by_hand_is_named_when_nothing_asks_for_it() -> None:
    report, plan = plan_for(NODE_PG)
    extra = Component(id="queue", type=ComponentType.SQS, rationale="somebody dropped it here")
    edited = plan.model_copy(update={"components": [*plan.components, extra]})
    assert reasons_for(report, edited, PRICES).unasked == ["queue"]
    without = [c for c in plan.components if c.type is not ComponentType.RDS]
    missing = plan.model_copy(update={"components": without})
    [store] = [r for r in reasons_for(report, missing, PRICES).requirements if "data:" in r.id]
    assert store.met_by == []
    assert store.note


def test_a_database_makes_backups_count_and_the_scores_follow_from_the_sizes() -> None:
    plan, found = reasons(repos.FASTAPI_POSTGRES)
    assert {c.id: c.weight for c in found.criteria}["data"] == 3
    assert scores(found, "aws_production") == {
        "price": 2,
        "availability": 5,
        "data": 5,
        "effort": 5,
        "growth": 5,
    }
    assert scores(found, "aws_small")["data"] == 1
    assert found.options[0].id == "aws_production"
    assert [o.suits for o in found.options] == sorted(
        (o.suits for o in found.options), reverse=True
    )
    prices = {o.id: o.monthly_usd for o in found.options}
    shape = shape_of(plan.components)
    assert prices["aws_production"] == total(estimate(PRESETS["production"], shape, PRICES))
    assert prices["own_server"] is None  # what it costs is not ours to say


def test_without_a_database_nobody_talks_about_backups() -> None:
    files = {**NODE_PG, "package.json": NODE_PG["package.json"].replace(',"pg":"8.13.0"', "")}
    _, found = reasons(files)
    assert "data" not in {c.id for c in found.criteria}
    assert all("data" not in {s.criterion for s in o.scores} for o in found.options)


def test_files_need_no_server() -> None:
    _, found = reasons(SITE)
    assert [o.id for o in found.options] == ["aws", "own_server"]
    assert found.options[0].suits > found.options[1].suits
    assert [o.name for o in found.left_out] == ["A container that serves the files"]


def test_what_was_left_out_says_why_for_this_code() -> None:
    _, found = reasons(repos.FASTAPI_POSTGRES)
    left = {o.name: o.reason for o in found.left_out}
    assert "connections to the database" in left["AWS Lambda"]
    assert "April 30, 2026" in left["AWS App Runner"]


def test_a_design_that_cannot_be_deployed_is_not_compared() -> None:
    report, plan = plan_for(NODE_PG)
    for changed, prices in ((plan.model_copy(update={"automated": False}), PRICES), (plan, None)):
        found = reasons_for(report, changed, prices)
        assert (found.criteria, found.options, found.left_out) == ([], [], [])
        assert found.requirements


def test_the_same_question_has_the_same_answer() -> None:
    assert reasons(FASTAPI_REDIS)[1] == reasons(FASTAPI_REDIS)[1]
