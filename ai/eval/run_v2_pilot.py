from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ai" / "src"))

from cloudpilot_ai import analyze_repository
from cloudpilot_ai.contracts import AnalysisRequest, RepositoryRef
from cloudpilot_ai.errors import Budget
from cloudpilot_ai.llm import GatewayConfig, MultiProviderGateway
from cloudpilot_ai.ports import FileEntry, FileListing
from cloudpilot_ai.trace import Tracer


BENCHMARK = ROOT / "ai/eval/benchmark_v2/annotations_real_reviewed_v2.json"
CLONES = ROOT / "ai/eval/benchmark_clones"


class LocalCloneGateway:
    """Read-only access to a verified local Git snapshot."""

    def __init__(self, root: Path):
        self.root = root.resolve()

    def list_files(self) -> FileListing:
        entries = []
        for directory, dirs, filenames in os.walk(self.root):
            dirs[:] = [d for d in dirs if d != ".git"]
            for filename in filenames:
                path = Path(directory) / filename
                if path.is_symlink() or not path.is_file():
                    continue
                entries.append(
                    FileEntry(
                        path=path.relative_to(self.root).as_posix(),
                        size=path.stat().st_size,
                    )
                )
        return FileListing(
            entries=sorted(entries, key=lambda item: item.path),
            truncated=False,
        )

    def read_file(self, path: str, max_bytes: int) -> bytes:
        full = (self.root / path).resolve()
        if self.root not in full.parents or full.is_symlink():
            raise ValueError("Unsafe repository path")
        content = full.read_bytes()
        if len(content) > max_bytes:
            raise ValueError("File exceeds read limit")
        return content


class NullSink:
    def run_started(self, agent: str, *, input_summary: dict[str, Any]) -> str:
        return "pilot-run"

    def task_started(
        self, run_id: str, task_type: str,
        *, input_summary: dict[str, Any] | None = None,
    ) -> str:
        return task_type

    def task_finished(self, task_id: str, **kwargs: Any) -> None:
        pass

    def run_finished(self, run_id: str, **kwargs: Any) -> None:
        pass

    def job_started(self) -> None:
        pass

    def report_ready(self, report: Any) -> None:
        pass

    def plan_ready(self, plan: Any) -> None:
        pass


def verified_clone(repo: str, expected_sha: str) -> Path:
    clone = CLONES / repo.replace("/", "_")
    if not clone.is_dir():
        raise RuntimeError(f"Missing clone: {repo}")

    result = subprocess.run(
        ["git", "-C", str(clone), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=True,
    )
    actual_sha = result.stdout.strip()
    if actual_sha != expected_sha:
        raise RuntimeError(
            f"Commit mismatch for {repo}: expected {expected_sha}, got {actual_sha}"
        )
    return clone


def make_gateway() -> MultiProviderGateway:
    env = dotenv_values(ROOT / ".env")

    def value(name: str) -> str | None:
        item = env.get(name)
        return str(item).strip() if item else None

    providers = ("groq", "anthropic", "openai", "gemini", "xai")
    keys = {p: value(f"{p.upper()}_API_KEY") for p in providers}
    priority = GatewayConfig.parse_priority(value("LLM_PROVIDER_PRIORITY"))

    prices = {}
    for provider in providers:
        raw = value(f"LLM_PRICE_{provider.upper()}")
        if raw:
            try:
                a, b = raw.split(",", 1)
                prices[provider] = (float(a.strip()), float(b.strip()))
            except ValueError:
                print(f"Warning: ignoring invalid price for {provider}")

    overrides = {
        p: value(f"LLM_MODEL_{p.upper()}") for p in providers
    }

    config = GatewayConfig(
        priority=priority,
        keys=keys,
        model_overrides=overrides,
        prices=prices,
        max_calls_per_job=6,
        max_tokens_per_job=60_000,
    )
    gateway = MultiProviderGateway(config)

    if not gateway.available:
        raise RuntimeError(
            "No LLM provider key was loaded from the project .env file."
        )
    return gateway


def analyze_one(
    repo: str,
    sha: str,
    clone: Path,
    *,
    use_llm: bool,
) -> dict[str, Any]:
    owner, name = repo.split("/", 1)
    gateway = make_gateway() if use_llm else None

    request = AnalysisRequest(
        job_id=uuid.uuid4(),
        correlation_id=f"v2-pilot-{repo.replace('/', '-')}",
        repository=RepositoryRef(
            owner=owner,
            name=name,
            branch="frozen-benchmark",
            commit_sha=sha,
        ),
        github_installation_ref="local-frozen-benchmark",
    )

    started = time.monotonic()
    with Tracer(NullSink()).run(
        "ANALYSIS",
        {"repository": repo, "commit": sha, "arm": "llm" if use_llm else "deterministic"},
    ) as run:
        report = analyze_repository(
            request,
            repository=LocalCloneGateway(clone),
            llm=gateway,
            run=run,
            budget=Budget(seconds=300),
        )

    elapsed_ms = round((time.monotonic() - started) * 1000)
    usage = run.usage
    if usage is None and gateway is not None:
        usage = gateway.usage()

    return {
        "repository": repo,
        "commit_sha": sha,
        "elapsed_ms": elapsed_ms,
        "usage": usage.model_dump(mode="json") if usage else None,
        "report": report.model_dump(mode="json"),
    }

def normalized_service_type(service: dict | None) -> str | None:
    if service is None:
        return None

    value = enum_value(service.get("service_type"))
    metadata = service.get("metadata") or {}
    is_static = bool(metadata.get("static_site"))

    if value == "worker":
        return "worker"
    if value == "api":
        return "http"
    if value == "web":
        return "static_site" if is_static else "http"

    return value

def enum_value(value: Any) -> Any:
    return value.value if hasattr(value, "value") else value


def score_cases(cases: list[dict], outputs: dict[str, dict]) -> dict:
    rows = []
    service_type_total = service_type_correct = 0
    port_total = port_correct = 0
    found_total = found_correct = 0

    for case in cases:
        decision = case["decision"]
        repo = case["repository"]
        report = outputs[repo]["report"]

        predicted_services = {
            str(s.get("path", ".")).rstrip("/") or ".": s
            for s in report.get("services", [])
        }
        path = case["service_path"].rstrip("/") or "."
        predicted = predicted_services.get(path)

        gold_type_state = decision["service_type"]
        gold_type = decision.get("service_type_value")
        gold_port_state = decision["port"]
        gold_port = decision.get("port_value")

        predicted_type = normalized_service_type(predicted)
        predicted_port = predicted.get("port") if predicted else None

        if gold_type_state == "known":
            service_type_total += 1
            type_correct = predicted_type == gold_type
            service_type_correct += int(type_correct)
        else:
            type_correct = None

        if gold_port_state == "known":
            port_total += 1
            port_correct_case = predicted_port == gold_port
            port_correct += int(port_correct_case)
        else:
            port_correct_case = None

        found_total += 1
        found_correct += int(predicted is not None)

        rows.append({
            "case_id": case["case_id"],
            "repository": repo,
            "service_path": path,
            "expected_service_type": gold_type if gold_type_state == "known" else None,
            "predicted_service_type": predicted_type,
            "service_type_correct": type_correct,
            "expected_port": gold_port if gold_port_state == "known" else None,
            "predicted_port": predicted_port,
            "port_correct": port_correct_case,
            "service_found": predicted is not None,
            "should_call_llm": case["should_call_llm"],
            "expected_action": case["expected_action"],
        })

    return {
        "cases": rows,
        "metrics": {
            "case_count": len(rows),
            "service_detection": {
                "found": found_correct,
                "total": found_total,
                "rate": found_correct / found_total if found_total else None,
            },
            "service_type": {
                "correct": service_type_correct,
                "total": service_type_total,
                "accuracy": service_type_correct / service_type_total
                if service_type_total else None,
            },
            "port": {
                "correct": port_correct,
                "total": port_total,
                "accuracy": port_correct / port_total if port_total else None,
            },
        },
    }


def main() -> None:
    benchmark = json.loads(BENCHMARK.read_text())
    cases = benchmark["cases"]

    # One analysis per unique repository per arm.
    repositories: dict[str, str] = {}
    for case in cases:
        repo = case["repository"]
        sha = case["commit_sha"]
        if repo in repositories and repositories[repo] != sha:
            raise RuntimeError(f"Conflicting frozen commits for {repo}")
        repositories[repo] = sha

    clones = {
        repo: verified_clone(repo, sha)
        for repo, sha in repositories.items()
    }

    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    output_dir = ROOT / "ai/eval/results_v2_pilot" / timestamp
    output_dir.mkdir(parents=True, exist_ok=False)

    all_outputs = {}
    for arm, use_llm in (("deterministic", False), ("groq_selective", True)):
        print(f"\nRunning {arm} arm...")
        arm_outputs = {}

        for index, (repo, sha) in enumerate(repositories.items(), 1):
            print(f"  [{index}/{len(repositories)}] {repo}")
            result = analyze_one(
                repo, sha, clones[repo], use_llm=use_llm
            )
            arm_outputs[repo] = result

        scored = score_cases(cases, arm_outputs)
        payload = {
            "arm": arm,
            "benchmark": benchmark["benchmark"],
            "benchmark_status": benchmark["status"],
            "repository_count": len(repositories),
            "analysis_results": arm_outputs,
            "evaluation": scored,
        }

        (output_dir / f"{arm}.json").write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
        )
        all_outputs[arm] = scored["metrics"]
        print("  Metrics:", json.dumps(scored["metrics"]))

    summary = {
        "created_at_utc": timestamp,
        "benchmark_file": str(BENCHMARK.relative_to(ROOT)),
        "benchmark_case_count": len(cases),
        "unique_repository_count": len(repositories),
        "frozen_commits_verified": True,
        "arms": all_outputs,
        "interpretation": (
            "V2 is primarily an accepted-deterministic preservation benchmark. "
            "All cases have should_call_llm=false; this is not an LLM rescue benchmark."
        ),
    }
    (output_dir / "summary.json").write_text(
        json.dumps(summary, indent=2) + "\n"
    )

    print(f"\nSaved results to: {output_dir}")
    print("No benchmark source files or repository snapshots were modified.")


if __name__ == "__main__":
    main()
