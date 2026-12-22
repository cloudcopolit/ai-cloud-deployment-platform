# Batch report protocol (owner request, Dec 22, 2026)

After **every batch** (and once more when all batches are done), Claude writes a batch report so the owner understands every change in detail and can decide what deserves an ADR, a new decision, or a comparison of options. No report = the batch is not done.

## Where it goes

- Repo: `project_context/batch-reports/batch-<N>.md` on `feat/fix-gaps` (English), committed with the batch PR and linked in the PR description.
- Claude Project "Cloudpilot": `claude/batch-reports/batch-<N>.md` (same text).
- `project_context/batch-reports/decisions-log.md`: one row appended per decision across all batches (running log).
- Chat: a summary in Egyptian Arabic (technical terms in English) with the link to the full report.

## Rules

1. **Evidence, not memory.** Every claim cites a commit SHA, file path, test/bench output or measured number. Mark judgment as **[J]**.
2. **Before vs after is mandatory** for every area touched, from the code as it was at the batch start (git diff from the base commit).
3. **Every decision gets the full analysis** (template §4), including the alternatives not taken and why.
4. **Market comparison** names real competitors and what they do, with sources and retrieval dates (search when unsure; no invented claims).
5. **Be honest about weaknesses.** Known bugs, shortcuts, tech debt, untested paths, gates that failed. Never present a design-only feature as built.
6. **No timelines** (owner rule): no dates or durations for future work.
7. Flag each decision as **ADR candidate: yes/no** with a proposed ADR title.

## Template

```markdown
# Batch <N> report: <name>
Base commit → head commit · PR link · date written

## 1. Summary
What this batch delivered in one paragraph; gates passed/failed.

## 2. Before → after
| Area | Before (base commit) | Now (head) | Difference / why it matters |
|---|---|---|---|

## 3. Current state
- Built and tested / partial / designed only (per area)
- Numbers: tests and coverage per package, dockerfile-bench x/8, deploy guard x/8, latency, image sizes, cost of test runs
- Gates: each exit criterion → PASS / FAIL with evidence

## 4. Decisions taken
### D<N>.<k>: <decision>
- Context: the problem that forced a choice
- Decision: what we chose
- Why: reasons, evidence
- Alternatives considered: option → why not (each)
- Strengths (+)
- Weaknesses / risks (−) and how we mitigate
- Market: what competitors do (Railway, Vercel, Flightcontrol, Render, Fly, Atlas-style tools…) with sources
- Reversibility: easy / costly / one-way
- Verdict [J]: differentiator · neutral · possible weakness
- ADR candidate: yes/no → "ADR-0xx: <title>"

## 5. Strengths of this batch
Features and decisions that make CloudPilot better than the market, and why.

## 6. Weaknesses and debt
Known issues, shortcuts, missing tests, security notes, limits, failed gates.

## 7. Decisions to revisit
Decisions that may be weaknesses → what to compare next (options table: option, pros, cons, cost, effort).

## 8. Market comparison (this batch's scope)
| Capability | CloudPilot now | Competitor A | Competitor B | Gap / edge |
|---|---|---|---|---|

## 9. Open questions for the owner
Decisions needing a human, proposed ADRs to write, options to compare.

## 10. Impact on next batch
What changed in the plan because of this batch.
```

## decisions-log.md row format

| ID | Batch | Decision | Alternatives rejected | Verdict | ADR | Status |
|---|---|---|---|---|---|---|
