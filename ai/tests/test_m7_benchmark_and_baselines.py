"""Stage M7 tests: CloudPilot-Bench-240 validator, baselines B1..B5, and Compose port collision."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from cloudpilot_ai.baselines import run_arm
from eval.benchmark_240.validator import validate_cases
from eval.run_benchmark_240 import _OfflineReplayLLM
from eval.score_benchmark_240 import score_records

from tests.fakes import SHA, MemoryRepo


def test_benchmark_240_has_240_cases_and_zero_family_leakage() -> None:
    path = Path(__file__).parents[1] / "eval" / "benchmark_240" / "cases_240.jsonl"
    records = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    assert len(records) == 240
    assert validate_cases(records) == []


def test_benchmark_360_has_360_cases_and_zero_family_leakage() -> None:
    path = Path(__file__).parents[1] / "eval" / "benchmark_240" / "cases_360.jsonl"
    records = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    assert len(records) == 360
    assert len({r["family_id"] for r in records}) == 70
    assert validate_cases(records) == []


def test_compose_image_host_port_collision_detected() -> None:
    repo = MemoryRepo(
        {
            "docker-compose.yml": (
                "services:\n"
                "  a:\n    image: nginx:1.25\n    ports: ['8080:80']\n"
                "  b:\n    image: httpd:2.4\n    ports: ['8080:80']\n"
            )
        }
    )
    res = run_arm(
        "B1_deterministic_only",
        repo_name="compose-collision",
        commit_sha=SHA,
        repository=repo,
        llm=None,
    )
    assert "CP-XLAYER-006" in res.rule_ids


def test_baselines_b1_b2_b5_and_scorer_integration() -> None:
    files: dict[str, str] = {
        # a program that does not say what it is; Microsoft.NET.Sdk.Worker would
        "Worker.csproj": '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
        "<OutputType>Exe</OutputType></PropertyGroup></Project>\n",
        "Dockerfile": (
            "FROM mcr.microsoft.com/dotnet/runtime:8.0\n"
            'USER app\nENTRYPOINT ["dotnet", "Worker.dll"]\n'
        ),
    }
    case: dict[str, Any] = {
        "case_id": "C8-TEST",
        "family_id": "C8_fam",
        "category": "C8",
        "split": "test",
        "files": files,
        "expected_rules": [],
        "expected_service_type": "worker",
        "expected_port": None,
        "expected_abstain": False,
    }
    repo = MemoryRepo(files)
    b1 = run_arm("B1_deterministic_only", repo_name="c8", commit_sha=SHA, repository=repo, llm=None)
    b5 = run_arm(
        "B5_proposed_conditional_graph",
        repo_name="c8",
        commit_sha=SHA,
        repository=repo,
        llm=_OfflineReplayLLM(case),
    )
    assert b1.llm_calls == 0
    assert b5.llm_calls == 1
    assert b5.predicted_service_type == "worker"

    summary = score_records(
        [
            {
                "case_id": "C8-TEST",
                "family_id": "C8_fam",
                "category": "C8",
                "split": "test",
                "arm": "B5_proposed_conditional_graph",
                "expected_rules": [],
                "expected_service_type": "worker",
                "expected_port": None,
                "expected_abstain": False,
                "predicted_rules": b5.rule_ids,
                "predicted_service_type": b5.predicted_service_type,
                "predicted_port": b5.predicted_port,
                "abstained": b5.abstained,
                "unverified_count": b5.unverified_count,
                "llm_calls": b5.llm_calls,
                "input_tokens": b5.input_tokens,
                "output_tokens": b5.output_tokens,
                "latency_ms": b5.latency_ms,
            }
        ],
        bootstrap_samples=10,
    )
    assert summary["arms"]["B5_proposed_conditional_graph"]["c8_rescue_accuracy"] == 1.0
