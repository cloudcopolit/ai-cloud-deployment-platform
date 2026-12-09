#!/usr/bin/env python3
"""Run CloudPilot deterministic, always-LLM, and selective-policy experiments."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cloudpilot_ai.contracts import AnalysisRequest, RepositoryRef
from cloudpilot_ai.analysis.agent import analyze_repository_with_trace
from cloudpilot_ai.analysis.policy import PolicyParams, PolicyMode
from cloudpilot_ai.llm.gateway import GatewayConfig, MultiProviderGateway
from cloudpilot_ai.trace import RunScope
from cloudpilot_ai.errors import Budget
from cloudpilot_ai.ontology import benchmark_type_of_detected_service
from tests.fakes import MemoryRepo, RecordingSink

BENCHMARK = ROOT / "eval" / "benchmark_v3" / "cases_template.jsonl"
CLONES = ROOT / "eval" / "benchmark_clones"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []

    return [
        json.loads(line)
        for line in path.read_text().splitlines()
        if line.strip()
    ]


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def repo_slug(repository: str) -> str:
    return repository.replace("/", "_")


def repo_path(repository: str) -> Path:
    return CLONES / repo_slug(repository)


def verify_commit(path: Path, expected: str) -> str:
    actual = subprocess.check_output(
        ["git", "-C", str(path), "rev-parse", "HEAD"],
        text=True,
    ).strip()

    if actual != expected:
        raise RuntimeError(
            f"Commit mismatch for {path.name}: "
            f"expected {expected}, got {actual}"
        )

    return actual


def load_repo(path: Path) -> MemoryRepo:
    files: dict[str, str] = {}

    ignored = {
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
    }

    for current, dirs, filenames in os.walk(path):
        dirs[:] = [d for d in dirs if d not in ignored]

        for filename in filenames:
            full = Path(current) / filename
            relative = full.relative_to(path).as_posix()

            try:
                content = full.read_text(
                    encoding="utf-8",
                    errors="replace",
                )
            except OSError:
                continue

            files[relative] = content

    return MemoryRepo(files)


def gateway_from_env() -> MultiProviderGateway:
    providers = ["groq", "anthropic", "openai", "gemini", "xai"]

    env_names = {
        "groq": ["GROQ_API_KEY"],
        "anthropic": ["ANTHROPIC_API_KEY"],
        "openai": ["OPENAI_API_KEY"],
        "gemini": ["GEMINI_API_KEY", "GOOGLE_API_KEY"],
        "xai": ["XAI_API_KEY"],
    }

    keys: dict[str, str | None] = {}

    for provider, names in env_names.items():
        keys[provider] = next(
            (os.getenv(name) for name in names if os.getenv(name)),
            None,
        )

    priority = GatewayConfig.parse_priority(
        os.getenv("CLOUDPILOT_LLM_PRIORITY", "groq,gemini,openai")
    )

    return MultiProviderGateway(
        GatewayConfig(
            priority=priority,
            keys=keys,
            model_overrides={
                "groq": os.getenv("GROQ_MODEL"),
                "anthropic": os.getenv("ANTHROPIC_MODEL"),
                "openai": os.getenv("OPENAI_MODEL"),
                "gemini": os.getenv("GEMINI_MODEL"),
                "xai": os.getenv("XAI_MODEL"),
            },
        )
    )


def model_dump(obj: Any) -> Any:
    """Convert nested model/dataclass/object values into JSON-safe structures."""
    if obj is None:
        return None

    if isinstance(obj, dict):
        return {str(k): model_dump(v) for k, v in obj.items()}

    if isinstance(obj, (list, tuple, set)):
        return [model_dump(x) for x in obj]

    if hasattr(obj, "model_dump"):
        try:
            return model_dump(obj.model_dump(mode="json"))
        except TypeError:
            return model_dump(obj.model_dump())

    if hasattr(obj, "dict") and callable(obj.dict):
        return model_dump(obj.dict())

    # Handles dataclasses and ordinary typed objects such as ServiceResolution.
    if hasattr(obj, "__dict__"):
        return model_dump(vars(obj))

    return obj


def normalize_prediction(task: str, value: Any) -> Any:
    if value is None:
        return None

    if task == "port":
        try:
            return int(value)
        except (ValueError, TypeError):
            return None

    return str(value).strip().lower()


def extract_service(report: Any, service_path: str) -> dict[str, Any] | None:
    data = model_dump(report)

    services = data.get("services", [])

    if not isinstance(services, list):
        return None

    target = service_path.strip("/")

    for service in services:
        if not isinstance(service, dict):
            continue

        path = (
            service.get("path")
            or service.get("root")
            or service.get("service_path")
            or ""
        )

        if str(path).strip("/") == target:
            return service

    # A single-service repository may have a root service.
    if len(services) == 1 and target in {"", "."}:
        return services[0]

    return None


def extract_prediction(
    report: Any,
    task: str,
    service_path: str,
) -> Any:
    service = extract_service(report, service_path)

    if service is None:
        return None

    if task == "service_type":
        return benchmark_type_of_detected_service(service)

    if task == "port":
        return normalize_prediction(
            task,
            service.get("port"),
        )

    raise ValueError(f"Unsupported task: {task}")

def policy_for_arm(arm: str) -> PolicyParams:
    if arm == "deterministic_only":
        return PolicyParams.deterministic_only()

    if arm == "always_llm":
        return PolicyParams(
            mode=PolicyMode.ALWAYS_LLM,
            require_evidence_files=False,
            escalate_conflicting_ports=False,
        )

    if arm == "runtime_selective_llm":
        return PolicyParams()

    raise ValueError(f"Unknown arm: {arm}")


def run_case(
    case: dict[str, Any],
    arm: str,
    repository: MemoryRepo,
    llm: MultiProviderGateway | None,
) -> dict[str, Any]:

    request = AnalysisRequest(
        job_id=uuid.uuid4(),
        correlation_id=f"experiment-{uuid.uuid4()}",
        repository=RepositoryRef(
            owner="benchmark",
            name=case["repository"].split("/")[-1],
            branch="benchmark",
            commit_sha=case["commit_sha"],
        ),
        github_installation_ref="benchmark",
        sub_path=case.get("service_path"),
    )

    sink = RecordingSink()
    run = RunScope(sink, f"experiment-{uuid.uuid4()}")

    policy = policy_for_arm(arm)

    # Independent deterministic baseline.
    baseline_sink = RecordingSink()
    baseline_run = RunScope(
        baseline_sink,
        f"baseline-{uuid.uuid4()}",
    )

    baseline_outcome = analyze_repository_with_trace(
        request,
        repository=repository,
        llm=None,
        run=baseline_run,
        budget=Budget(seconds=300),
        policy=PolicyParams.deterministic_only(),
    )

    deterministic_prediction = extract_prediction(
        baseline_outcome.report,
        case["task"],
        case["service_path"],
    )

    gateway = llm

    if arm == "deterministic_only":
        gateway = None

    usage_before = (
        gateway.usage()
        if gateway is not None
        else None
    )

    started = time.perf_counter()

    outcome = analyze_repository_with_trace(
        request,
        repository=repository,
        llm=gateway,
        run=run,
        budget=Budget(seconds=300),
        policy=policy,
    )

    latency_ms = int(
        (time.perf_counter() - started) * 1000
    )

    report = outcome.report

    # Keep the independent deterministic-only result separate from the
    # prediction produced by this experimental arm.
    final_prediction = extract_prediction(
        report,
        case["task"],
        case["service_path"],
    )

    resolution = outcome.resolution
    call_attempted = bool(
        resolution is not None and resolution.call_attempted
    )
    failure_code = (
        resolution.failure_code
        if resolution is not None
        else None
    )
    call_failed = call_attempted and failure_code is not None
    call_succeeded = call_attempted and not call_failed

    usage_after = (
        gateway.usage()
        if gateway is not None
        else None
    )

    # `llm_called` is retained for compatibility and now means that a
    # provider request was attempted, including attempts that failed.
    llm_called = call_attempted
    input_tokens = 0
    output_tokens = 0
    cost_usd = None
    llm_latency_ms = 0

    if usage_after is not None:
        input_tokens = usage_after.input_tokens - (
            usage_before.input_tokens if usage_before else 0
        )

        output_tokens = usage_after.output_tokens - (
            usage_before.output_tokens if usage_before else 0
        )

        llm_latency_ms = usage_after.latency_ms - (
            usage_before.latency_ms if usage_before else 0
        )

        if usage_after.cost_usd is not None:
            before_cost = (
                usage_before.cost_usd
                if usage_before and usage_before.cost_usd is not None
                else 0
            )

            cost_usd = usage_after.cost_usd - before_cost

    resolution_details = []

    if resolution is not None:
        resolution_details = [
            model_dump(item)
            for item in resolution.details
        ]

    # Evidence validity is task-specific: classification evidence and port
    # evidence are validated independently by the resolver.
    evidence_field = {
        "service_type": "evidence_valid_type",
        "port": "evidence_valid_port",
    }.get(case["task"])
    evidence_values = [
        item.get(evidence_field)
        for item in resolution_details
        if isinstance(item, dict)
        and evidence_field is not None
        and item.get(evidence_field) is not None
    ]
    evidence_valid = all(evidence_values) if evidence_values else None

    return {
        "case_id": case["case_id"],
        "repository": case["repository"],
        "commit_sha": case["commit_sha"],
        "service_path": case["service_path"],
        "task": case["task"],
        "split": case["split"],
        "policy": arm,
        "gold": case["gold"],
        "deterministic_prediction": deterministic_prediction,
        "final_prediction": final_prediction,
        "llm_called": llm_called,
        "llm_call_attempted": call_attempted,
        "llm_call_succeeded": call_succeeded,
        "llm_call_failed": call_failed,
        "llm_failure_code": failure_code,
        "llm_failure_message": (
            resolution.failure_message
            if resolution is not None
            else None
        ),
        "llm_failure_details": (
            resolution.failure_details
            if resolution is not None
            else {}
        ),
        "abstained": final_prediction is None,
        "evidence_valid": evidence_valid,
        "evidence_valid_type": (
            all(
                item["evidence_valid_type"]
                for item in resolution_details
                if isinstance(item, dict)
                and item.get("evidence_valid_type") is not None
            )
            if any(
                isinstance(item, dict)
                and item.get("evidence_valid_type") is not None
                for item in resolution_details
            )
            else None
        ),
        "evidence_valid_port": (
            all(
                item["evidence_valid_port"]
                for item in resolution_details
                if isinstance(item, dict)
                and item.get("evidence_valid_port") is not None
            )
            if any(
                isinstance(item, dict)
                and item.get("evidence_valid_port") is not None
                for item in resolution_details
            )
            else None
        ),
        "latency_ms": latency_ms,
        "llm_latency_ms": llm_latency_ms,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cost_usd": cost_usd,
        "resolution_details": resolution_details,
        "policy_decisions": [
            item.as_dict()
            for item in outcome.plan.decisions
        ],
        "llm_skipped_reason": outcome.llm_skipped_reason,
        "report": model_dump(report),
    }


def main() -> int:
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--benchmark",
        type=Path,
        default=BENCHMARK,
    )

    parser.add_argument(
        "--split",
        choices=["development", "validation", "test"],
        default="development",
    )

    parser.add_argument(
        "--arms",
        nargs="+",
        default=[
            "deterministic_only",
            "always_llm",
            "runtime_selective_llm",
        ],
    )

    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "eval" / "results",
    )

    parser.add_argument(
        "--offline",
        action="store_true",
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=0,
    )

    args = parser.parse_args()

    cases = read_jsonl(args.benchmark)

    cases = [
        case
        for case in cases
        if case.get("split") == args.split
    ]

    if args.limit:
        cases = cases[:args.limit]

    if not cases:
        print(
            f"No cases found for split={args.split!r}. "
            "Populate the benchmark before running the experiment."
        )
        return 2

    args.output_dir.mkdir(parents=True, exist_ok=True)

    run_id = datetime.now(timezone.utc).strftime(
        "%Y%m%dT%H%M%SZ"
    )

    run_dir = args.output_dir / f"selective_{run_id}"

    run_dir.mkdir(exist_ok=False)

    llm = (
        None
        if args.offline
        else gateway_from_env()
    )

    if llm is not None and not llm.available:
        print(
            "WARNING: No LLM provider configured. "
            "LLM arms will not produce real model results."
        )

    records = []

    for case in cases:
        repo = repo_path(case["repository"])

        if not repo.exists():
            raise RuntimeError(
                f"Repository clone missing: {repo}"
            )

        actual_commit = verify_commit(
            repo,
            case["commit_sha"],
        )

        print(
            f"\nCase: {case['case_id']} "
            f"({case['repository']} @ {actual_commit[:12]})"
        )

        repository = load_repo(repo)

        for arm in args.arms:
            print(f"  Running {arm}...")
            case_llm = None if args.offline else gateway_from_env()

            record = run_case(
                case,
                arm,
                repository,
                case_llm,
            )

            records.append(record)

            print(
                f"    prediction={record['final_prediction']} "
                f"llm_called={record['llm_called']} "
                f"latency={record['latency_ms']}ms"
            )

    result_file = run_dir / "records.jsonl"

    with result_file.open("w") as f:
        for record in records:
            f.write(json.dumps(record, default=str) + "\n")

    metadata = {
        "run_id": run_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "benchmark": str(args.benchmark),
        "benchmark_sha256": sha256_file(args.benchmark),
        "split": args.split,
        "arms": args.arms,
        "offline": args.offline,
        "provider_configured": bool(llm and llm.available),
        "case_count": len(cases),
        "record_count": len(records),
        "repository_commits": sorted({
            (case["repository"], case["commit_sha"])
            for case in cases
        }),
    }

    (run_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=2, default=str) + "\n"
    )

    print("\nExperiment completed.")
    print(f"Results: {run_dir}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
