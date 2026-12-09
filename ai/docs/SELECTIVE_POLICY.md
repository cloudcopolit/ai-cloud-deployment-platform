# Runtime Selective LLM Resolution Policy (`cloudpilot_ai.analysis.policy`)

## 1. Purpose
`policy.py` implements CloudPilot's uncertainty-gated routing rule: deterministic analysis always executes first, and an LLM is invoked **only** when structural uncertainty remains *and* citable repository evidence exists without self-contradiction.

## 2. Structural Switches (`PolicyParams`)
No tuned numeric confidence thresholds are used. Behavior is governed solely by structural switches:

| Field | Default | Meaning |
| :--- | :--- | :--- |
| `mode` | `PolicyMode.SELECTIVE` | `deterministic_only`, `always_llm`, or `runtime_selective_llm` |
| `apply_rule` | `fill_unresolved_only` | Production rule (ADR-015): never overrides deterministic findings |
| `require_evidence_files` | `True` | Escalates to `ASK_USER` when no citable excerpt file exists |
| `escalate_conflicting_ports` | `True` | Escalates to `ASK_USER` when shown excerpts declare $>1$ distinct directive-backed port |
| `max_services_per_call` | `20` | Caps services per bounded LLM request; overflow escalates to `ASK_USER` |

## 3. Four Per-Service Actions (`PolicyAction`)
1. `accept_deterministic`: `unresolved_reason(svc) is None` (type and port resolved deterministically).
2. `skip`: `svc.static_site` is `True`.
3. `ask_user`: unresolved, but either `evidence_files` is empty (`no_citable_evidence`), excerpts declare conflicting ports (`conflicting_port_evidence`), or the service cap is exceeded (`over_call_service_cap`).
4. `ask_llm`: unresolved *and* non-conflicting citable evidence exists.

## 4. Zero Benchmark Leakage Invariant
`plan_resolution(facts, params)` reads `Facts` only. `tests/test_selective_policy.py` enforces via AST inspection that neither `policy.py` nor `ambiguity.py` ever references benchmark fields (`gold`, `expected_action`, `should_call_llm`, `annotation_status`).
