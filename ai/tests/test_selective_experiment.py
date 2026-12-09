from __future__ import annotations

from types import SimpleNamespace

import eval.run_selective_experiment as rse
from cloudpilot_ai.analysis.ambiguity import ResolutionOutcome
from cloudpilot_ai.analysis.policy import (
    PolicyAction,
    PolicyPlan,
    ServiceDecision,
)
from cloudpilot_ai.errors import ErrorCode

from tests.fakes import MemoryRepo, report


class FakeGateway:
    def usage(self):
        return SimpleNamespace(
            input_tokens=0,
            output_tokens=0,
            latency_ms=0,
            cost_usd=None,
        )


def test_run_case_serializes_provider_failure_details(monkeypatch) -> None:
    failure_details: dict[str, str | int | float | bool | None] = {
        "attempts": "groq:invalid_request:http=413:bytes=123456"
    }

    baseline_report = report()
    experimental_report = report()

    baseline_outcome = SimpleNamespace(report=baseline_report)

    resolution = ResolutionOutcome(
        summary={"error": ErrorCode.LLM_UNAVAILABLE.value},
        call_attempted=True,
        failure_code=ErrorCode.LLM_UNAVAILABLE.value,
        failure_message="Every configured language-model provider failed",
        failure_details=failure_details,
    )

    decision = ServiceDecision(
        root=".",
        name="example",
        action=PolicyAction.ASK_LLM,
        reason_code="mode_always_llm",
        reason="Always use the language model",
        evidence_files=[],
    )

    experimental_outcome = SimpleNamespace(
        report=experimental_report,
        resolution=resolution,
        plan=PolicyPlan(
            params=rse.policy_for_arm("always_llm"),
            decisions=[decision],
        ),
        llm_skipped_reason=None,
    )

    outcomes = iter([baseline_outcome, experimental_outcome])
    calls = []

    def fake_analyze(*args, **kwargs):
        calls.append(kwargs)
        return next(outcomes)

    monkeypatch.setattr(
        rse,
        "analyze_repository_with_trace",
        fake_analyze,
    )

    gateway = FakeGateway()

    case = {
        "case_id": "serializer-413",
        "repository": "benchmark/example",
        "commit_sha": "a" * 40,
        "service_path": ".",
        "task": "service_type",
        "split": "test",
        "gold": "api",
    }

    record = rse.run_case(
        case=case,
        arm="always_llm",
        repository=MemoryRepo({}),
        llm=gateway,  # type: ignore[arg-type]
    )

    assert len(calls) == 2
    assert calls[0]["llm"] is None
    assert calls[1]["llm"] is gateway

    assert record["llm_called"] is True
    assert record["llm_call_attempted"] is True
    assert record["llm_call_failed"] is True
    assert record["llm_call_succeeded"] is False

    assert record["llm_failure_code"] == ErrorCode.LLM_UNAVAILABLE.value
    assert record["llm_failure_message"]
    assert record["llm_failure_details"] == failure_details

    assert record["deterministic_prediction"] is None
    assert record["final_prediction"] is None
