"""The Architect's optional LLM refinement uses the LLMGateway port (complete_json).

It used to look for a `complete_structured` method that no gateway has, so the model was never
called. These tests pin the port method, the extra assumptions, and that any failure keeps the
deterministic plan.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

from cloudpilot_ai.architecture.recommender import ArchitectureRefinement, recommend_architecture

from tests.test_workload_profile import _report


@dataclass
class RecordingGateway:
    """Implements only the LLMGateway port: `available` and `complete_json`."""

    reply: ArchitectureRefinement | Exception
    calls: list[dict[str, Any]] = field(default_factory=list)
    available: bool = True

    def complete_json(self, *, task: str, system: str, user: str, schema: type) -> Any:
        self.calls.append({"task": task, "system": system, "user": user, "schema": schema})
        if isinstance(self.reply, Exception):
            raise self.reply
        usage = SimpleNamespace(provider="anthropic", model="m", input_tokens=10, output_tokens=5)
        return SimpleNamespace(data=self.reply, usage=usage)


def test_the_architect_calls_the_gateway_port_and_keeps_its_assumptions() -> None:
    gw = RecordingGateway(
        ArchitectureRefinement(
            additional_assumptions=["Traffic peaks during business hours.", "  ", "Use HTTPS."]
        )
    )
    baseline = recommend_architecture(_report(), source_analysis_id=uuid4())
    plan = recommend_architecture(_report(), source_analysis_id=uuid4(), llm=gw)

    assert len(gw.calls) == 1
    call = gw.calls[0]
    assert call["task"] == "architecture_refinement"
    assert call["schema"] is ArchitectureRefinement
    assert "FastAPI + PostgreSQL" in call["user"]
    statements = [a.statement for a in plan.assumptions]
    assert "Traffic peaks during business hours." in statements
    assert "Use HTTPS." in statements
    assert len(plan.assumptions) == len(baseline.assumptions) + 2  # the blank one is dropped
    assert [c.id for c in plan.components] == [c.id for c in baseline.components]


def test_a_failing_model_keeps_the_deterministic_plan() -> None:
    baseline = recommend_architecture(_report(), source_analysis_id=uuid4())
    plan = recommend_architecture(
        _report(), source_analysis_id=uuid4(), llm=RecordingGateway(RuntimeError("provider down"))
    )
    assert [a.statement for a in plan.assumptions] == [a.statement for a in baseline.assumptions]
    assert plan.cost.monthly_total == baseline.cost.monthly_total


def test_an_unavailable_gateway_is_not_called() -> None:
    gw = RecordingGateway(ArchitectureRefinement(), available=False)
    recommend_architecture(_report(), source_analysis_id=uuid4(), llm=gw)
    assert gw.calls == []
