"""Inspect deterministic service candidates before and after report assembly.

Usage:
    python eval/diagnose_candidates.py \
        --repos eval/benchmark_clones \
        --labels eval/labels.yaml
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

import run_eval as evaluator
import cloudpilot_ai.analysis.agent as agent_module
from cloudpilot_ai.analysis.ambiguity import (
    ambiguous_services,
    _excerpt_files,
)


def enum_value(value: Any) -> Any:
    return getattr(value, "value", value)


def inspect_candidate(
    svc: Any,
    final_paths: set[str],
    ambiguous_paths: set[str],
) -> dict[str, Any]:
    return {
        "path": svc.root,
        "name": svc.name,
        "language": svc.language,
        "framework": svc.framework,
        "service_type": enum_value(svc.service_type),
        "port": svc.port,
        "confidence": svc.confidence,
        "port_confidence": svc.port_confidence,
        "port_source": svc.port_source,
        "static_site": svc.static_site,
        "dockerfile": svc.dockerfile,
        "entry_command": svc.entry_command,
        "health": svc.health,
        "candidate_evidence": [
            ev.model_dump(mode="json") for ev in svc.evidence
        ],
        "evidence_count": len(svc.evidence),
        "selected_by_ambiguity_resolver": svc.root in ambiguous_paths,
        "included_in_final_report": svc.root in final_paths,
    }


def inspect_resolver_evidence(facts: Any) -> None:
    """Print the exact files and excerpts available to the ambiguity resolver."""

    for svc in ambiguous_services(facts):
        # This diagnostic is specifically for the Voting App worker.
        if svc.root != "worker":
            continue

        print(f"\n===== Resolver evidence: {svc.root} =====")

        selected_files = _excerpt_files(facts, svc)

        if not selected_files:
            print("No files selected for the resolver.")

        for path in selected_files:
            content = facts.snapshot.files[path]
            excerpt = content[:3000]

            print({
                "path": path,
                "kind": enum_value(facts.snapshot.kinds[path]),
                "file_characters": len(content),
                "excerpt_characters": len(excerpt),
                "excerpt_truncated": len(content) > 3000,
                "contains_worker_loop": (
                    "ListLeftPopAsync" in excerpt
                ),
            })

        print("===== End resolver evidence =====\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)

    parser.add_argument(
        "--repos",
        type=Path,
        required=True,
    )

    parser.add_argument(
        "--labels",
        type=Path,
        default=Path(__file__).with_name("labels.yaml"),
    )

    parser.add_argument(
        "--out",
        type=Path,
        default=None,
    )

    args = parser.parse_args()

    labels = yaml.safe_load(
        args.labels.read_text(encoding="utf-8")
    )

    output_dir = args.out or (
        Path(__file__).with_name(
            "diagnostics_candidates_"
            + datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        )
    )

    output_dir.mkdir(parents=True, exist_ok=True)

    all_candidates = []
    evidence_records = []
    repository_summaries = []

    original_assemble = agent_module.assemble

    def capture_assemble(facts: Any, **kwargs: Any) -> Any:
        # Capture deterministic state immediately before report assembly.
        ambiguous_paths = {
            svc.root for svc in ambiguous_services(facts)
        }

        # Temporary diagnostic: inspect the actual resolver input.
        inspect_resolver_evidence(facts)

        report = original_assemble(facts, **kwargs)

        final_paths = {
            svc.path for svc in report.services
        }

        repository = kwargs["repository"]
        repo_name = f"{repository.owner}/{repository.name}"

        candidates = [
            inspect_candidate(
                svc,
                final_paths,
                ambiguous_paths,
            )
            for svc in facts.services.values()
        ]

        expected_services = {
            item["path"]: item
            for item in labels["repositories"][repo_name].get(
                "services", []
            )
        }

        for candidate in candidates:
            expected = expected_services.get(
                candidate["path"],
                {},
            )

            candidate["repository"] = repo_name
            candidate["expected_service"] = bool(expected)
            candidate["expected_framework"] = expected.get("framework")
            candidate["expected_port"] = expected.get("port")

            all_candidates.append(candidate)

            evidence_records.append({
                "repository": repo_name,
                "candidate_path": candidate["path"],
                "evidence": candidate["candidate_evidence"],
            })

        missing_type = sum(
            c["service_type"] is None
            for c in candidates
        )

        missing_port = sum(
            c["port"] is None
            for c in candidates
        )

        missing_http_port = sum(
            c["service_type"] in ("api", "web")
            and not c["static_site"]
            and c["port"] is None
            for c in candidates
        )

        repository_summaries.append({
            "repository": repo_name,
            "candidate_count": len(candidates),
            "final_service_count": len(report.services),
            "excluded_candidate_count": sum(
                not c["included_in_final_report"]
                for c in candidates
            ),
            "missing_type_count": missing_type,
            "missing_port_count": missing_port,
            "missing_http_port_count": missing_http_port,
            "ambiguity_selected_count": len(ambiguous_paths),
            "truncated": facts.snapshot.truncated,
            "files_scanned": len(facts.snapshot.files),
        })

        return report

    try:
        agent_module.assemble = capture_assemble

        for full_name, label in labels["repositories"].items():
            owner, name = full_name.split("/")
            clone = args.repos / f"{owner}_{name}"

            if not clone.is_dir():
                print(
                    f"Skipping missing clone: {full_name}",
                    file=sys.stderr,
                )
                continue

            sha = (
                clone / ".git" / "HEAD"
            ).read_text().strip()

            if sha.startswith("ref:"):
                ref = sha.split(" ", 1)[1]
                ref_path = clone / ".git" / ref

                sha = (
                    ref_path.read_text().strip()
                    if ref_path.exists()
                    else "0" * 40
                )

            report, ms = evaluator.analyze(
                clone,
                owner,
                name,
                label.get("branch", "main"),
                sha,
            )

            print(
                f"Analyzed {full_name}: "
                f"{len(report.services)} final services, "
                f"{ms} ms"
            )

    finally:
        agent_module.assemble = original_assemble

    # Candidate inventory CSV.
    csv_path = output_dir / "candidate_inventory.csv"

    columns = [
        "repository",
        "path",
        "name",
        "language",
        "framework",
        "service_type",
        "port",
        "confidence",
        "port_confidence",
        "port_source",
        "static_site",
        "dockerfile",
        "selected_by_ambiguity_resolver",
        "included_in_final_report",
        "expected_service",
        "expected_framework",
        "expected_port",
        "evidence_count",
    ]

    with csv_path.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as f:
        writer = csv.DictWriter(
            f,
            fieldnames=columns,
        )

        writer.writeheader()

        for candidate in all_candidates:
            writer.writerow({
                key: candidate.get(key)
                for key in columns
            })

    # Detailed evidence JSON.
    evidence_path = output_dir / "candidate_evidence.json"

    evidence_path.write_text(
        json.dumps(evidence_records, indent=2) + "\n",
        encoding="utf-8",
    )

    # Summary JSON.
    type_counts = Counter(
        str(c["service_type"])
        for c in all_candidates
    )

    summary = {
        "repositories_analyzed": len(repository_summaries),
        "total_candidates": len(all_candidates),
        "total_final_services": sum(
            r["final_service_count"]
            for r in repository_summaries
        ),
        "total_excluded_candidates": sum(
            r["excluded_candidate_count"]
            for r in repository_summaries
        ),
        "missing_type_candidates": sum(
            c["service_type"] is None
            for c in all_candidates
        ),
        "missing_port_candidates": sum(
            c["port"] is None
            for c in all_candidates
        ),
        "missing_http_port_candidates": sum(
            c["service_type"] in ("api", "web")
            and not c["static_site"]
            and c["port"] is None
            for c in all_candidates
        ),
        "ambiguity_selected_candidates": sum(
            c["selected_by_ambiguity_resolver"]
            for c in all_candidates
        ),
        "service_type_distribution": dict(type_counts),
        "confidence_values": [
            c["confidence"]
            for c in all_candidates
        ],
        "port_confidence_values": [
            c["port_confidence"]
            for c in all_candidates
        ],
        "repositories": repository_summaries,
    }

    summary_path = output_dir / "diagnostic_summary.json"

    summary_path.write_text(
        json.dumps(summary, indent=2) + "\n",
        encoding="utf-8",
    )

    print("\nDiagnostic complete.")
    print(f"Output directory: {output_dir}")
    print(f"Repositories: {summary['repositories_analyzed']}")
    print(f"Candidates: {summary['total_candidates']}")
    print(f"Final services: {summary['total_final_services']}")
    print(f"Excluded candidates: {summary['total_excluded_candidates']}")
    print(f"Missing types: {summary['missing_type_candidates']}")
    print(f"Missing ports: {summary['missing_port_candidates']}")
    print(
        "Ambiguity-selected: "
        f"{summary['ambiguity_selected_candidates']}"
    )

    return 0


if __name__ == "__main__":
    sys.exit(main())