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

from cloudpilot_ai.architecture.recommender import (
    ArchitectureRefinement,
    _contradicts_plan,
    recommend_architecture,
)
from cloudpilot_ai.contracts import Finding, Severity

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
            additional_assumptions=[
                "Traffic peaks during business hours.",
                "  ",
                "Sessions are stateless.",
            ]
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
    assert "Sessions are stateless." in statements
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


def test_statements_that_contradict_the_plan_are_dropped() -> None:
    """Seen live: a NAT gateway the plan does not have, and /health instead of /healthz."""
    baseline = recommend_architecture(_report(), source_analysis_id=uuid4())
    health = next(c.config["health_path"] for c in baseline.components if "health_path" in c.config)
    gw = RecordingGateway(
        ArchitectureRefinement(
            additional_assumptions=[
                "Outbound traffic goes through a NAT gateway.",
                f"The health check uses {health}x for readiness.",
            ]
        )
    )
    plan = recommend_architecture(_report(), source_analysis_id=uuid4(), llm=gw)
    assert [a.statement for a in plan.assumptions] == [a.statement for a in baseline.assumptions]

    http_only = baseline.model_copy(
        update={
            "risks": [Finding(code="HTTP_ONLY", severity=Severity.WARNING, message="Plain HTTP.")]
        }
    )
    claim = "The load balancer terminates HTTPS using an ACM certificate."
    assert _contradicts_plan(claim, http_only)
    assert not _contradicts_plan(claim, baseline)

    ok = RecordingGateway(
        ArchitectureRefinement(
            additional_assumptions=[f"The app answers {health} within 5 seconds."]
        )
    )
    kept = recommend_architecture(_report(), source_analysis_id=uuid4(), llm=ok)
    assert kept.assumptions[-1].statement == f"The app answers {health} within 5 seconds."


def test_the_model_sees_the_whole_plan() -> None:
    gw = RecordingGateway(ArchitectureRefinement())
    recommend_architecture(_report(), source_analysis_id=uuid4(), llm=gw)
    user = gw.calls[0]["user"]
    assert "Risk SINGLE_TASK" in user
    assert "health_path=" in user
    assert "never contradict" in gw.calls[0]["system"]
