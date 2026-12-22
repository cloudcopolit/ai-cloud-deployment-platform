# 17 · CloudPilot-Jocks 1.0: own specialized model (future, NOT now)

Status: idea approved for the plan, **not to be implemented yet** (owner, Dec 22, 2026). Revisit after batch 1–3 ship and production data exists.

## Idea

Not a model from scratch. A compound system: an open-weight model (8B–32B, e.g. Qwen family or gpt-oss-20b; check commercial licenses) fine-tuned on CloudPilot's narrow tasks, used inside the existing deterministic engine and verifiers, with a router that falls back to Claude when confidence is low or a verifier rejects the output. Wins: accuracy per cost on narrow tasks, latency, and **offline use for on-prem banks/government** with the Host Agent. Will not beat Claude on general reasoning; keep the router.

Tasks: Dockerfile generation, analysis gap filling (AppSpec), plan explanation/risks, build/deploy failure diagnosis and fix plans, grounded chatbot.

## Legal constraint

Anthropic's Commercial Terms (D.4) forbid using the Services to build a competing product, including training competing AI models, without approval; the support article lists open-ended text generation models and using Outputs as training targets as prohibited. So **never train Jocks on Claude outputs** unless Anthropic gives written permission. Data must come from open models whose licenses allow it, execution results, and the team's own labels.

## Data (verifiable by execution)

- 5k–20k public repos with permissive licenses across stacks.
- Per repo: generate Dockerfile → build in sandbox → run → health check; success/failure is the label.
- Fault injection (wrong port, missing env, broken dependency) for diagnosis examples.
- ~500 human-reviewed gold examples from the team.
- Later: opt-in, anonymized production traces (no secrets, no code retained beyond consent).

## Training

1. SFT with LoRA/QLoRA (TRL, Unsloth or Axolotl) on verified successes.
2. DPO with success-vs-failure pairs for the same repo.
3. RL with verifiable rewards (e.g. GRPO): build passes + policy checks pass + health check passes + lower cost.
4. Agentic use with tools (read files, hadolint, `tofu validate`, sandbox build), outputs still through GroundingGate and policy engine; humans still approve.

## Evaluation and rollout

Real-repo benchmark (100–300 repos): unattended deploy rate, Dockerfile build pass rate, diagnosis accuracy, cost and latency per run. Ship only if it beats the Claude baseline there. Rough cost: LoRA on 8B = hours on one GPU (tens of dollars per run); 32B/RL = hundreds; sandbox builds for data are the main cost. Serve with vLLM; at low volume the API stays cheaper, own model pays off for on-prem and scale.

## Phases (when started)

| Phase | Scope |
|---|---|
| 0 | Log every LLM call with its outcome (build/deploy success) in the gateway: data flywheel + real-repo benchmark (overlaps batch 1 WS2) |
| 1 | Jocks-Docker 8B, SFT |
| 2 | Failure diagnosis + fix plans, DPO + RL |
| 3 | Jocks 1.0 behind the router in production; offline package for the Host Agent |
