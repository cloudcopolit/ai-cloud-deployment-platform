#!/usr/bin/env python3

import json
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

RESULTS = Path("eval/results/selective_20261122T063519Z/records.jsonl")

records = [
    json.loads(line)
    for line in RESULTS.read_text().splitlines()
]

policies = defaultdict(list)

for record in records:
    policies[record["policy"]].append(record)

print(f"Total records: {len(records)}")
print(f"Unique cases: {len(set(r['case_id'] for r in records))}")

for policy, rows in policies.items():

    n = len(rows)

    correct = sum(
        r["final_prediction"] == r["gold"]
        for r in rows
    )

    calls = sum(
        r["llm_called"]
        for r in rows
    )

    abstentions = sum(
        r["abstained"]
        for r in rows
    )

    latencies = [r["latency_ms"] for r in rows]

    llm_latencies = [
        r["llm_latency_ms"]
        for r in rows
        if r["llm_called"]
    ]

    costs = [
        r["cost_usd"]
        for r in rows
        if r["cost_usd"] is not None
    ]

    skipped: defaultdict[str, int] = defaultdict(int)

    for r in rows:
        reason = r.get("llm_skipped_reason")

        if reason:
            skipped[reason] += 1

    print("\n" + "=" * 60)
    print(f"POLICY: {policy}")
    print("=" * 60)

    print(f"Cases: {n}")
    print(f"Correct: {correct}/{n}")
    print(f"Accuracy: {correct/n:.2%}")
    print(f"LLM calls: {calls}/{n}")
    print(f"LLM call rate: {calls/n:.2%}")
    print(f"Abstentions: {abstentions}")
    print(f"Mean latency: {mean(latencies):.2f} ms")
    print(f"Median latency: {median(latencies):.2f} ms")

    if llm_latencies:
        print(f"Mean LLM latency: {mean(llm_latencies):.2f} ms")

    if costs:
        print(f"Total cost: ${sum(costs):.6f}")

    if skipped:
        print("\nLLM skip reasons:")

        for reason, count in skipped.items():
            print(f"  {count}: {reason}")

    # Accuracy by task
    tasks = defaultdict(list)

    for r in rows:
        tasks[r["task"]].append(r)

    print("\nAccuracy by task:")

    for task, task_rows in tasks.items():

        task_correct = sum(
            r["final_prediction"] == r["gold"]
            for r in task_rows
        )

        print(
            f"  {task}: "
            f"{task_correct}/{len(task_rows)} "
            f"({task_correct/len(task_rows):.2%})"
        )
