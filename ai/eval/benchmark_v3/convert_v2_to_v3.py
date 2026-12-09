#!/usr/bin/env python3

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

SOURCE = ROOT / "eval/benchmark_v2/annotations_real_reviewed_v2.json"
OUTPUT = ROOT / "eval/benchmark_v3/cases_template.jsonl"

data = json.loads(SOURCE.read_text())
records = []

excluded = []

for case in data["cases"]:
    case_id = case["case_id"]

    # Exclude the case whose LLM decision conflicts with the rescue candidate.
    if case_id == "V2-REAL-001":
        excluded.append((case_id, "annotation disagreement"))
        continue

    decision = case.get("decision", {})
    repository = case["repository"]
    commit_sha = case["commit_sha"]
    service_path = case["service_path"]

    evidence = case.get("evidence", [])

    # Preserve only evidence relevant to the target.
    def convert_evidence(task):
        relevant = [
            e for e in evidence
            if e.get("supports") in {
                task,
                "deployment_role",
                "service_type",
                "port",
            }
        ]

        return [
            {
                "path": e["path"],
                "start_line": e["start_line"],
                "end_line": e["end_line"],
                "rationale": e.get("supports", "annotation evidence"),
            }
            for e in relevant
        ]

    service_type = decision.get("service_type_value")

    if (
        decision.get("service_type") == "known"
        and service_type is not None
    ):
        records.append({
            "case_id": f"{case_id}-service_type",
            "repository": repository,
            "commit_sha": commit_sha,
            "service_path": service_path,
            "task": "service_type",
            "split": "development",
            "gold": str(service_type).strip().lower(),
            "gold_evidence": convert_evidence("service_type"),
            "annotation_status": "draft",
        })

    port = decision.get("port_value")

    if port is not None:
        try:
            port = int(port)
        except (ValueError, TypeError):
            pass

        records.append({
            "case_id": f"{case_id}-port",
            "repository": repository,
            "commit_sha": commit_sha,
            "service_path": service_path,
            "task": "port",
            "split": "development",
            "gold": port,
            "gold_evidence": convert_evidence("port"),
            "annotation_status": "draft",
        })

OUTPUT.parent.mkdir(parents=True, exist_ok=True)

OUTPUT.write_text(
    "\n".join(json.dumps(r) for r in records) + "\n"
)

print(f"Source cases: {len(data['cases'])}")
print(f"Generated task records: {len(records)}")
print(f"Excluded cases: {excluded}")
print(f"Output: {OUTPUT}")
print("\nTask counts:")

for task in ["service_type", "port"]:
    print(task, sum(r["task"] == task for r in records))
