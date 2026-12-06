#!/usr/bin/env python3
"""Run controlled 5-arm + ablation evaluation on CloudPilot-Bench-240."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from cloudpilot_ai.agents.specialists import RemediationOutput  # noqa: E402
from cloudpilot_ai.analysis.ambiguity import AmbiguityAnswer, ServiceAnswer  # noqa: E402
from cloudpilot_ai.baselines import ArmName, run_arm  # noqa: E402
from cloudpilot_ai.baselines.arms import _SingleLLMFinding, _SingleLLMResponse  # noqa: E402
from cloudpilot_ai.contracts import Usage  # noqa: E402
from cloudpilot_ai.intelligence import ArtifactCache  # noqa: E402
from cloudpilot_ai.llm.gateway import GatewayConfig, MultiProviderGateway  # noqa: E402
from cloudpilot_ai.ports import LLMResponse  # noqa: E402
from eval.score_benchmark_240 import score_records  # noqa: E402
from tests.fakes import SHA, MemoryRepo  # noqa: E402

ARMS: list[ArmName] = [
    "B1_deterministic_only",
    "B2_single_llm",
    "B3_det_plus_single_llm",
    "B4_fixed_multi_agent",
    "B5_proposed_conditional_graph",
    "A3_no_grounding_gate",
]


class _OfflineReplayLLM:
    """Deterministic offline LLM simulator for reproducible non-network ablation benchmarking."""

    available = True

    def __init__(self, case: dict[str, Any]) -> None:
        self._case = case
        self._usage = Usage(provider="offline-replay", model="replay-sim")

    def usage(self) -> Usage:
        return self._usage.model_copy()

    def complete_json(
        self, *, task: str, system: str, user: str, schema: type[BaseModel]
    ) -> LLMResponse:
        in_tok = max(80, len(user) // 4)
        out_tok = 45
        self._usage = Usage(
            provider="offline-replay",
            model="replay-sim",
            calls=self._usage.calls + 1,
            input_tokens=self._usage.input_tokens + in_tok,
            output_tokens=self._usage.output_tokens + out_tok,
            cost_usd=round((self._usage.cost_usd or 0.0) + in_tok * 1e-6 + out_tok * 2e-6, 6),
            latency_ms=self._usage.latency_ms + 12,
        )
        if schema is AmbiguityAnswer:
            st = self._case["expected_service_type"]
            kind = "worker" if st == "worker" else ("http" if st == "http" else "unknown")
            ev_file = (
                "Dockerfile"
                if "Dockerfile" in self._case["files"]
                else next(iter(self._case["files"]))
            )
            return LLMResponse(
                data=AmbiguityAnswer(
                    services=[
                        ServiceAnswer(
                            path=".",
                            kind=kind,  # type: ignore[arg-type]
                            port=self._case["expected_port"],
                            evidence_file=ev_file,
                            reason="replay",
                        )
                    ]
                ),
                usage=self.usage(),
            )
        if schema is _SingleLLMResponse:
            # Simulates raw LLM without deterministic rules: misses rules & cites 1 fake path
            rules = self._case["expected_rules"]
            findings = [
                _SingleLLMFinding(
                    rule_id=r,
                    title=f"LLM detected {r}",
                    file_path=next(iter(self._case["files"])),
                )
                for r in rules[:1]
            ]
            if self._case["category"] in {"C1", "C3"}:
                findings.append(
                    _SingleLLMFinding(
                        rule_id="CP-LLM-HALLUCINATED",
                        title="Unverified finding",
                        file_path="nonexistent/hallucinated.tf",
                    )
                )
            return LLMResponse(
                data=_SingleLLMResponse(
                    service_type=self._case["expected_service_type"],
                    port=self._case["expected_port"],
                    findings=findings,
                ),
                usage=self.usage(),
            )
        if schema is RemediationOutput:
            return LLMResponse(
                data=RemediationOutput(
                    summary="Prioritized remediation based on verified findings.",
                    priority_actions=["Address BLOCKER findings before deploy."],
                ),
                usage=self.usage(),
            )
        return LLMResponse(data=schema.model_validate({}), usage=self.usage())


def _live_gateway_from_env() -> MultiProviderGateway:
    """Build a MultiProviderGateway honoring both CLOUDPILOT_* and LLM_* env vars."""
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--benchmark",
        type=Path,
        default=ROOT / "eval" / "benchmark_240" / "cases_240.jsonl",
    )
    ap.add_argument("--split", default="test", choices=["development", "validation", "test", "all"])
    ap.add_argument("--mode", default="offline_replay", choices=["offline_replay", "live"])
    ap.add_argument("--limit-per-category", type=int, default=0)
    ap.add_argument("--sleep", type=float, default=0.0)
    ap.add_argument("--arms", nargs="+", default=list(ARMS))
    ap.add_argument(
        "--out",
        type=Path,
        default=ROOT / "eval" / "benchmark_240" / "results_test_offline.json",
    )
    args = ap.parse_args()

    cases = [json.loads(line) for line in args.benchmark.read_text().splitlines() if line.strip()]
    if args.split != "all":
        cases = [c for c in cases if c["split"] == args.split]
    if args.limit_per_category > 0:
        selected: list[dict[str, Any]] = []
        counts: dict[str, int] = {}
        for c in cases:
            cat = c["category"]
            if counts.get(cat, 0) < args.limit_per_category:
                selected.append(c)
                counts[cat] = counts.get(cat, 0) + 1
        cases = selected

    selected_arms: list[ArmName] = args.arms
    live_gw = _live_gateway_from_env() if args.mode == "live" else None

    records: list[dict[str, Any]] = []
    cache = ArtifactCache()
    for case in cases:
        repo = MemoryRepo(case["files"])
        for arm in selected_arms:
            llm: Any = (
                None
                if arm == "B1_deterministic_only"
                else (_OfflineReplayLLM(case) if args.mode == "offline_replay" else live_gw)
            )
            res = run_arm(
                arm,
                repo_name=case["case_id"].lower(),
                commit_sha=SHA,
                repository=repo,
                llm=llm,
                cache=cache,
            )
            records.append(
                {
                    "case_id": case["case_id"],
                    "family_id": case["family_id"],
                    "category": case["category"],
                    "split": case["split"],
                    "arm": arm,
                    "expected_rules": case["expected_rules"],
                    "expected_service_type": case["expected_service_type"],
                    "expected_port": case["expected_port"],
                    "expected_abstain": case["expected_abstain"],
                    "predicted_rules": res.rule_ids,
                    "predicted_service_type": res.predicted_service_type,
                    "predicted_port": res.predicted_port,
                    "abstained": res.abstained,
                    "unverified_count": res.unverified_count,
                    "llm_calls": res.llm_calls,
                    "input_tokens": res.input_tokens,
                    "output_tokens": res.output_tokens,
                    "latency_ms": res.latency_ms,
                }
            )
            if args.sleep > 0 and args.mode == "live" and arm != "B1_deterministic_only":
                time.sleep(args.sleep)

    summary = score_records(records)
    payload = {
        "execution_mode": (
            "live_deterministic_plus_offline_llm_replay"
            if args.mode == "offline_replay"
            else "live_llm"
        ),
        "split": args.split,
        "cases": len(cases),
        "records": len(records),
        "summary": summary,
    }
    args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
