"""A push brings new code into the design that already runs."""

from __future__ import annotations

from uuid import UUID, uuid4

from cloudpilot_ai.architecture import design_architecture, edit_architecture_turn
from cloudpilot_ai.architecture.follow import Followed, follow_design
from cloudpilot_ai.contracts import ArchitecturePlan

from tests.test_analysis_golden import analyze as report

APP = {
    "requirements.txt": "fastapi==0.115.0\nuvicorn==0.30.0\n",
    "main.py": "from fastapi import FastAPI\napp = FastAPI()\n",
    "Dockerfile": "FROM python:3.12\nCOPY . .\nEXPOSE 8000\nCMD uvicorn main:app --port 8000\n",
}
OLD, NEW = UUID(int=1), uuid4()


def follow(new: dict[str, str], current: ArchitecturePlan | None = None) -> Followed:
    before = report(APP)
    plan = current or design_architecture(before, source_analysis_id=OLD, region="eu-west-1")
    return follow_design(plan, before, report({**APP, **new}), source_analysis_id=NEW)


def test_code_that_needs_nothing_new_keeps_the_design() -> None:
    result = follow({"main.py": APP["main.py"] + "# faster\n", "docs/readme.md": "hello"})
    assert result.same
    assert result.plan.source_analysis_id == OLD


def test_a_new_port_follows_the_code() -> None:
    result = follow({"Dockerfile": APP["Dockerfile"].replace("8000", "9000")})
    assert (result.added, result.removed, len(result.changed)) == ([], [], 1)
    [service] = [c for c in result.plan.components if c.id == result.changed[0]]
    assert service.config["container_port"] == 9000
    assert result.plan.source_analysis_id == NEW
    assert result.plan.region == "eu-west-1"


def test_a_part_the_code_needs_now_is_named() -> None:
    result = follow({"requirements.txt": APP["requirements.txt"] + "redis==5.0.8\n"})
    assert result.added == ["cache"]
    assert result.plan.cost.monthly_total > follow({}).plan.cost.monthly_total


def test_an_edited_design_is_priced_like_a_new_one() -> None:
    needs = report({**APP, "requirements.txt": APP["requirements.txt"] + "redis==5.0.8\n"})
    designed = design_architecture(needs, source_analysis_id=NEW, region="eu-west-1")
    plan = design_architecture(report(APP), source_analysis_id=OLD, region="eu-west-1")
    edited = edit_architecture_turn(plan, chat_message="add redis").plan
    assert edited.cost.monthly_total == designed.cost.monthly_total


def test_what_a_person_changed_stays() -> None:
    before = report({**APP, "requirements.txt": APP["requirements.txt"] + "redis==5.0.8\n"})
    plan = design_architecture(before, source_analysis_id=OLD, region="eu-west-1")
    [service] = [c for c in plan.components if c.type == "ecs_service"]
    service.config["health_path"] = "/up"
    without = plan.model_copy(
        update={
            "components": [
                c.model_copy(update={"depends_on": [d for d in c.depends_on if d != "cache"]})
                for c in plan.components
                if c.id != "cache"
            ]
        }
    )
    code = {
        "requirements.txt": APP["requirements.txt"] + "redis==5.0.8\n",
        "Dockerfile": APP["Dockerfile"].replace("8000", "9000"),
    }
    result = follow_design(without, before, report({**APP, **code}), source_analysis_id=NEW)
    assert result.added == []  # the cache was taken out on purpose
    [service] = [c for c in result.plan.components if c.type == "ecs_service"]
    assert (service.config["health_path"], service.config["container_port"]) == ("/up", 9000)


def test_a_part_a_person_added_stays() -> None:
    plan = design_architecture(report(APP), source_analysis_id=OLD, region="eu-west-1")
    edited = edit_architecture_turn(plan, chat_message="add redis").plan
    result = follow({"Dockerfile": APP["Dockerfile"].replace("8000", "9000")}, edited)
    assert "cache-redis" in {c.id for c in result.plan.components}
    assert result.added == result.removed == []


def test_code_cloudpilot_cannot_deploy_is_not_forced_into_the_design() -> None:
    result = follow({"requirements.txt": APP["requirements.txt"] + "elasticsearch==8.15.0\n"})
    assert not result.plan.automated
    assert not result.same
