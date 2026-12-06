# Master Research Execution Log

| Timestamp (UTC) | Stage / Experiment | Scope & Mode | Key Observed Outcome | Artifact / Commit |
| :--- | :--- | :--- | :--- | :--- |
| `2026-11-18` | V1 Baseline Evaluation | `15` OSS repos (`37` services), deterministic-only | `1.00` precision/recall/port/rec accuracy (dev overfit set) | `ai/eval/results_verified/20261118T194916Z/eval-20261118.json` |
| `2026-11-19` | V2 Pilot (Groq) | `18` V2 cases (`17` deterministic + `1` `.NET` worker) | Selective rescued `V2-REAL-001` (`16/17 -> 17/17`) with `5.9%` call rate | `ai/eval/results_v2_pilot/20261119T113101Z/` |
| `2026-11-22` | V3 Draft Selective Run | `30` draft dev cases (`0` ambiguous cases) | `always_llm` hit Groq HTTP `413` on 12-service monorepo (`0` rescue opportunities) | `ai/eval/results/final_groq_20261122T085903Z/` |
| `2026-12-06` | Phase 0–3 Audit & Baseline Snapshot | `189` unit tests + 24 edge-case probes | Identified 24 concrete defects (redaction bypasses, reserved ID crash, port hijack, etc.) | `8d5b1de` (`phase1-validation-fixes`) |
| `2026-12-06` | Stages M0–M6 Rebuild | Epistemic `CIR`, 6 graphs, AWS registry, `GroundingGate`, LangGraph | `209 passed`, all Ruff checks green, all 24 baseline defects addressed | `494456f`..`df3bc09` (`research/ai-subsystem-v2`) |
| `2026-12-06` | Stage M7 `Bench-240` + V1 Eval | `120` locked test cases (`offline_replay`) + `15` V1 repos | `212 passed`; `B5` `1.00` F1 / `1.00` task acc (`88%` fewer LLM calls than `B4`, `p=0.001` vs `B1`/`B2`) | `ad7968e` |
| `2026-12-06` | Stage M8 Expansion & Live Groq | `360` cases (`70` families, `180` test) `offline_replay` + `10`-case live Groq (`qwen/qwen3.8-27b`) | `213 passed`; `Bench-360` test (`n=180`): `B5` `0.9796` micro-F1 / `1.0` task acc (`36` calls vs `296` for `B4`, `p=0.001` vs `B1`, `p=0.002` vs `B2`); live Groq (`n=10`): `B5` `1.0` micro-F1 / `0.9` task acc vs `B2` `0.0` micro-F1 / `0.1` task acc (`p=0.006`) | `cases_360.jsonl` / `bench360_live_groq.json` |
| `2026-12-06` | Stage M9 Real OSS Suite (`benchmark_real_v4`) | `20` newly cloned pinned-SHA OSS repos (Compose, Celery, Terraform AWS, K8s, CFN, CDK), live Groq (`qwen/qwen3.8-27b`) | `B5` `0.8` non-abstained, `22` rules across `14` repos, `0` unverified, `23` LLM calls (`133.5 ms` median) vs `B2` `0.0` non-abstained, `0` rules (`143.5 ms` median) | `eval/benchmark_real_v4/results_real_v4_live.json` |
