import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "selective_eval",
    Path(__file__).parents[1] / "eval" / "selective_eval.py",
)
assert SPEC is not None
assert SPEC.loader is not None
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


def test_attempt_success_failure_and_legacy_aliases_are_reported_separately():
    rows = [
        {
            "case_id": "1",
            "repository": "r1",
            "task": "service_type",
            "policy": "selective",
            "gold": "http",
            "deterministic_prediction": "worker",
            "final_prediction": "http",
            "llm_call_attempted": True,
            "llm_call_succeeded": True,
            "llm_call_failed": False,
            "evidence_valid_type": True,
        },
        {
            "case_id": "2",
            "repository": "r2",
            "task": "service_type",
            "policy": "selective",
            "gold": "worker",
            "deterministic_prediction": "worker",
            "final_prediction": "http",
            "llm_call_attempted": True,
            "llm_call_succeeded": False,
            "llm_call_failed": True,
            "llm_failure_code": "provider_timeout",
            "evidence_valid_type": False,
        },
        {
            "case_id": "3",
            "repository": "r3",
            "task": "service_type",
            "policy": "selective",
            "gold": "http",
            "deterministic_prediction": "http",
            "final_prediction": "http",
            "llm_call_attempted": False,
            "llm_call_succeeded": False,
            "llm_call_failed": False,
        },
    ]

    result = mod.evaluate(rows, bootstrap_samples=25, seed=1)
    group = result["groups"]["selective::service_type"]

    assert group["llm_call_attempts"] == 2
    assert group["llm_successful_calls"] == 1
    assert group["llm_failed_calls"] == 1
    assert group["llm_attempt_rate"] == 2 / 3
    assert group["llm_success_rate"] == 1 / 3
    assert group["llm_failure_rate"] == 1 / 3
    assert group["llm_call_rate"] == 2 / 3
    assert group["rescued_errors"] == 1
    assert group["rescue_precision_over_attempts"] == 0.5
    assert group["rescue_precision_over_calls"] == 0.5
    assert group["evidence_valid_rate"] == 0.5

    summary = mod.comparative_summary(result)["selective"]
    assert summary["llm_attempt_rate"] == 2 / 3
    assert summary["llm_call_rate"] == 2 / 3
    assert summary["llm_success_rate"] == 1 / 3
    assert summary["llm_failure_rate"] == 1 / 3


def test_evidence_validity_is_task_specific():
    rows = [
        {
            "case_id": "type",
            "repository": "r1",
            "task": "service_type",
            "policy": "selective",
            "gold": "http",
            "deterministic_prediction": None,
            "final_prediction": "http",
            "evidence_valid_type": True,
            "evidence_valid_port": False,
        },
        {
            "case_id": "port",
            "repository": "r2",
            "task": "port",
            "policy": "selective",
            "gold": 8080,
            "deterministic_prediction": None,
            "final_prediction": 8080,
            "evidence_valid_type": False,
            "evidence_valid_port": True,
        },
    ]
    groups = mod.evaluate(rows, bootstrap_samples=0)["groups"]
    assert groups["selective::service_type"]["evidence_valid_rate"] == 1.0
    assert groups["selective::port"]["evidence_valid_rate"] == 1.0


def test_call_accounting_rejects_impossible_status_combinations():
    row = {
        "case_id": "bad",
        "repository": "r1",
        "task": "service_type",
        "policy": "selective",
        "gold": "http",
        "deterministic_prediction": None,
        "final_prediction": "http",
        "llm_call_attempted": False,
        "llm_call_succeeded": True,
        "llm_call_failed": False,
    }
    with pytest.raises(ValueError, match="requires llm_call_attempted"):
        mod.evaluate([row], bootstrap_samples=0)
