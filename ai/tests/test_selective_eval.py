import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "selective_eval", Path(__file__).parents[1] / "eval" / "selective_eval.py"
)
assert SPEC is not None
assert SPEC.loader is not None
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


def test_rescue_harm_call_rate_and_cost():
    rows = [
        {
            "case_id": "1",
            "repository": "r1",
            "task": "service_type",
            "policy": "selective",
            "gold": "http",
            "deterministic_prediction": "worker",
            "llm_called": True,
            "llm_prediction": "http",
            "final_prediction": "http",
            "cost_usd": 0.01,
            "latency_ms": 100,
            "evidence_valid": True,
        },
        {
            "case_id": "2",
            "repository": "r2",
            "task": "service_type",
            "policy": "selective",
            "gold": "worker",
            "deterministic_prediction": "worker",
            "llm_called": True,
            "llm_prediction": "http",
            "final_prediction": "http",
            "cost_usd": 0.01,
            "latency_ms": 200,
            "evidence_valid": False,
        },
        {
            "case_id": "3",
            "repository": "r3",
            "task": "service_type",
            "policy": "selective",
            "gold": "http",
            "deterministic_prediction": "http",
            "llm_called": False,
            "llm_prediction": None,
            "final_prediction": "http",
        },
    ]
    result = mod.evaluate(rows, bootstrap_samples=50, seed=1)["groups"]["selective::service_type"]
    assert result["final_accuracy"] == 2 / 3
    assert result["deterministic_accuracy"] == 2 / 3
    assert result["llm_call_rate"] == 2 / 3
    assert result["rescued_errors"] == 1
    assert result["harmful_interventions"] == 1
    assert result["rescue_precision_over_calls"] == 0.5
    assert result["total_cost_usd"] == 0.02
    assert result["repository_count"] == 3


def test_missing_required_field_fails():
    with pytest.raises(ValueError, match="repository"):
        mod.evaluate([{"case_id": "x"}])
