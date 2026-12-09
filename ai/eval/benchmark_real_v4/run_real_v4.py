#!/usr/bin/env python3
"""Run CloudPilot baseline arms on the 20-repo real-world OSS benchmark (benchmark_real_v4)."""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from cloudpilot_ai.baselines import ArmName, run_arm  # noqa: E402
from cloudpilot_ai.intelligence import ArtifactCache  # noqa: E402
from cloudpilot_ai.llm.gateway import GatewayConfig, MultiProviderGateway  # noqa: E402
from cloudpilot_ai.ports import FileEntry, FileListing  # noqa: E402

DEFAULT_ARMS: list[ArmName] = [
    "B1_deterministic_only",
    "B2_single_llm",
    "B5_proposed_conditional_graph",
]


class LocalDirRepository:
    """Read-only RepositoryGateway backed by a shallow-cloned local directory."""

    def __init__(self, root: Path, max_files: int = 2000) -> None:
        self._root = root
        self._max_files = max_files

    def list_files(self) -> FileListing:
        entries: list[FileEntry] = []
        truncated = False
        for path in sorted(self._root.rglob("*")):
            if ".git" in path.parts or not path.is_file():
                continue
            rel = path.relative_to(self._root).as_posix()
            try:
                size = path.stat().st_size
            except OSError:
                continue
            entries.append(FileEntry(path=rel, size=size))
            if len(entries) >= self._max_files:
                truncated = True
                break
        return FileListing(entries=entries, truncated=truncated)

    def read_file(self, path: str, max_bytes: int) -> bytes:
        target = (self._root / path).resolve()
        if not str(target).startswith(str(self._root.resolve())):
            raise ValueError(f"Path escapes repository root: {path}")
        with target.open("rb") as fh:
            return fh.read(max_bytes)


def _live_gateway_from_env() -> MultiProviderGateway:
    env_names = {
        "groq": ["GROQ_API_KEY"],
        "anthropic": ["ANTHROPIC_API_KEY"],
        "openai": ["OPENAI_API_KEY"],
        "gemini": ["GEMINI_API_KEY", "GOOGLE_API_KEY"],
        "xai": ["XAI_API_KEY"],
    }
    keys = {
        provider: next((os.getenv(n) for n in names if os.getenv(n)), None)
        for provider, names in env_names.items()
    }
    priority_raw = (
        os.getenv("CLOUDPILOT_LLM_PRIORITY") or os.getenv("LLM_PROVIDER_PRIORITY") or "groq,gemini"
    )
    model_overrides = {
        "groq": os.getenv("GROQ_MODEL") or os.getenv("LLM_MODEL_GROQ"),
        "anthropic": os.getenv("ANTHROPIC_MODEL") or os.getenv("LLM_MODEL_ANTHROPIC"),
        "openai": os.getenv("OPENAI_MODEL") or os.getenv("LLM_MODEL_OPENAI"),
        "gemini": os.getenv("GEMINI_MODEL") or os.getenv("LLM_MODEL_GEMINI"),
        "xai": os.getenv("XAI_MODEL") or os.getenv("LLM_MODEL_XAI"),
    }
    return MultiProviderGateway(
        GatewayConfig(
            priority=GatewayConfig.parse_priority(priority_raw),
            keys=keys,
            model_overrides=model_overrides,
        )
    )


def _summarize(
    records: list[dict[str, Any]],
    labels: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    by_arm: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        by_arm.setdefault(rec["arm"], []).append(rec)

    summary: dict[str, Any] = {}
    for arm, rows in sorted(by_arm.items()):
        latencies = [r["latency_ms"] for r in rows]
        entry: dict[str, Any] = {
            "repos": len(rows),
            "non_abstained_rate": round(
                sum(1 for r in rows if not r["abstained"]) / max(len(rows), 1), 4
            ),
            "total_rules_triggered": sum(len(r["rule_ids"]) for r in rows),
            "repos_with_findings": sum(1 for r in rows if r["rule_ids"]),
            "total_unverified_blocked": sum(r["unverified_count"] for r in rows),
            "total_llm_calls": sum(r["llm_calls"] for r in rows),
            "llm_call_rate": round(sum(r["llm_calls"] for r in rows) / max(len(rows), 1), 4),
            "total_input_tokens": sum(r["input_tokens"] for r in rows),
            "total_output_tokens": sum(r["output_tokens"] for r in rows),
            "median_latency_ms": round(statistics.median(latencies), 2) if latencies else 0.0,
        }
        if labels:
            labeled_rows = [r for r in rows if r["slug"] in labels]
            n = max(len(labeled_rows), 1)
            svc_ok = sum(
                1
                for r in labeled_rows
                if r["predicted_service_type"] == labels[r["slug"]]["expected_service_type"]
            )
            port_ok = sum(
                1 for r in labeled_rows if r["predicted_port"] == labels[r["slug"]]["expected_port"]
            )
            abs_ok = sum(
                1 for r in labeled_rows if r["abstained"] == labels[r["slug"]]["expected_abstain"]
            )
            task_ok = sum(
                1
                for r in labeled_rows
                if (
                    r["predicted_service_type"] == labels[r["slug"]]["expected_service_type"]
                    and r["predicted_port"] == labels[r["slug"]]["expected_port"]
                    and r["abstained"] == labels[r["slug"]]["expected_abstain"]
                )
            )
            entry.update(
                {
                    "service_type_accuracy": round(svc_ok / n, 4),
                    "port_accuracy": round(port_ok / n, 4),
                    "abstention_accuracy": round(abs_ok / n, 4),
                    "task_accuracy": round(task_ok / n, 4),
                }
            )
        summary[arm] = entry
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--manifest",
        type=Path,
        default=ROOT / "eval" / "benchmark_real_v4" / "manifest.json",
    )
    ap.add_argument(
        "--labels",
        type=Path,
        default=ROOT / "eval" / "benchmark_real_v4" / "labels_real_v4.json",
    )
    ap.add_argument(
        "--clones-dir", type=Path, default=ROOT / "eval" / "benchmark_real_v4" / "clones"
    )
    ap.add_argument("--mode", default="live", choices=["deterministic", "live"])
    ap.add_argument("--arms", nargs="+", default=list(DEFAULT_ARMS))
    ap.add_argument("--sleep", type=float, default=1.0)
    ap.add_argument(
        "--out",
        type=Path,
        default=ROOT / "eval" / "benchmark_real_v4" / "results_real_v4_live.json",
    )
    args = ap.parse_args()

    manifest = json.loads(args.manifest.read_text())
    labels = json.loads(args.labels.read_text()) if args.labels.exists() else None
    live_gw = _live_gateway_from_env() if args.mode == "live" else None
    cache = ArtifactCache()
    records: list[dict[str, Any]] = []

    for item in manifest:
        repo_dir = args.clones_dir / item["slug"]
        if not repo_dir.exists():
            continue
        repo = LocalDirRepository(repo_dir)
        for arm in args.arms:
            if args.mode == "deterministic" and arm != "B1_deterministic_only":
                continue
            llm = None if arm == "B1_deterministic_only" else live_gw
            res = run_arm(
                arm,
                repo_name=item["repo"],
                commit_sha=item["commit_sha"],
                repository=repo,
                llm=llm,
                cache=cache,
            )
            records.append(
                {
                    "repo": item["repo"],
                    "slug": item["slug"],
                    "stratum": item["stratum"],
                    "commit_sha": item["commit_sha"],
                    "arm": arm,
                    "predicted_service_type": res.predicted_service_type,
                    "predicted_port": res.predicted_port,
                    "abstained": res.abstained,
                    "rule_ids": res.rule_ids,
                    "unverified_count": res.unverified_count,
                    "llm_calls": res.llm_calls,
                    "input_tokens": res.input_tokens,
                    "output_tokens": res.output_tokens,
                    "latency_ms": res.latency_ms,
                }
            )
            if args.mode == "live" and arm != "B1_deterministic_only" and args.sleep > 0:
                time.sleep(args.sleep)

    payload = {
        "execution_mode": args.mode,
        "repos_evaluated": len({r["repo"] for r in records}),
        "summary": _summarize(records, labels=labels),
        "records": records,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {"repos_evaluated": payload["repos_evaluated"], "summary": payload["summary"]}, indent=2
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
