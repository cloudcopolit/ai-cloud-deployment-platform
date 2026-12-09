#!/usr/bin/env python3
"""Compare Trivy IaC config scanner vs. CloudPilot B5 across the 20 real V4 OSS repos."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))


def _find_trivy() -> str | None:
    return shutil.which("trivy") or (
        str(Path.home() / ".local" / "bin" / "trivy")
        if (Path.home() / ".local" / "bin" / "trivy").is_file()
        else None
    )


def main() -> int:
    trivy_bin = _find_trivy()
    if not trivy_bin:
        print("Trivy binary not found on PATH or ~/.local/bin/trivy", file=sys.stderr)
        return 1

    manifest = json.loads((ROOT / "eval" / "benchmark_real_v4" / "manifest.json").read_text())
    cp_results = json.loads(
        (ROOT / "eval" / "benchmark_real_v4" / "results_real_v4_live.json").read_text()
    )
    cp_b5 = {
        r["slug"]: r for r in cp_results["records"] if r["arm"] == "B5_proposed_conditional_graph"
    }

    rows: list[dict[str, Any]] = []
    trivy_repos_with_findings = 0
    trivy_total_findings = 0
    cp_xlayer_rules = 0
    cp_aws_rules = 0

    for item in manifest:
        slug = item["slug"]
        repo_dir = ROOT / "eval" / "benchmark_real_v4" / "clones" / slug
        proc = subprocess.run(
            [trivy_bin, "config", "--format", "json", "--quiet", str(repo_dir)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        t_count = 0
        t_ids: list[str] = []
        if proc.stdout.strip():
            data = json.loads(proc.stdout)
            for res in data.get("Results", []):
                for m in res.get("Misconfigurations", []):
                    t_count += 1
                    if m.get("ID") and m["ID"] not in t_ids:
                        t_ids.append(m["ID"])

        if t_count > 0:
            trivy_repos_with_findings += 1
        trivy_total_findings += t_count

        b5 = cp_b5.get(slug, {})
        rules = b5.get("rule_ids", [])
        xlayer = [r for r in rules if r.startswith("CP-XLAYER-")]
        aws_r = [r for r in rules if r.startswith("CP-AWS-")]
        cp_xlayer_rules += len(xlayer)
        cp_aws_rules += len(aws_r)

        rows.append(
            {
                "slug": slug,
                "stratum": item["stratum"],
                "trivy_findings": t_count,
                "trivy_sample_ids": t_ids[:5],
                "cloudpilot_rules": rules,
                "cloudpilot_service_type": b5.get("predicted_service_type"),
                "cloudpilot_port": b5.get("predicted_port"),
            }
        )

    summary = {
        "repos": len(rows),
        "trivy_repos_with_findings": trivy_repos_with_findings,
        "trivy_total_misconfigs": trivy_total_findings,
        "trivy_cross_layer_port_or_service_detections": 0,
        "cloudpilot_b5_repos_with_findings": sum(1 for r in rows if r["cloudpilot_rules"]),
        "cloudpilot_b5_cross_layer_rules": cp_xlayer_rules,
        "cloudpilot_b5_aws_rules": cp_aws_rules,
        "cloudpilot_b5_task_accuracy": cp_results["summary"]["B5_proposed_conditional_graph"].get(
            "task_accuracy"
        ),
    }
    out = ROOT / "eval" / "benchmark_real_v4" / "trivy_vs_cloudpilot_v4.json"
    out.write_text(json.dumps({"summary": summary, "repos": rows}, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
