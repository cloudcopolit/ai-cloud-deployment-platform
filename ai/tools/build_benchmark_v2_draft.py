#!/usr/bin/env python3
"""
Create and validate CloudPilot benchmark-v2 draft annotations.

Run from the CloudPilot `ai` directory:
    python tools/build_benchmark_v2_draft.py

This script:
- verifies the six candidate repositories are at their recorded commits;
- extracts evidence excerpts from the checked-out files (never invents excerpts);
- writes a v2 schema, protocol, candidate annotations, and validation report;
- leaves eval/labels.yaml and all v1 benchmark files untouched.

The generated annotations are drafts for human review, not benchmark ground truth.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path.cwd()
CLONES = ROOT / "eval" / "benchmark_clones"
OUT = ROOT / "eval" / "benchmark_v2"
OUT.mkdir(parents=True, exist_ok=True)

REPOS = {
    "voting": ("dockersamples_example-voting-app", "63e9150ca17af4ed05880d4245e486481f73fcb4", "dockersamples/example-voting-app"),
    "mdn_html": ("mdn_beginner-html-site", "6cf801f2ce32e60e3be46038b85f0ee5f9dd0ef9", "mdn/beginner-html-site"),
    "mdn_todo": ("mdn_todo-react", "d28218cfb353d474c0cb51b495325db6eb908622", "mdn/todo-react"),
    "spring": ("spring-projects_spring-petclinic", "500158f732419217507c7656904b8e6aa1bcc0d6", "spring-projects/spring-petclinic"),
    "vercel": ("vercel_commerce", "f7521d57d29f0eb3d23c1399cf9bb299d61fcd21", "vercel/commerce"),
    "delivery": ("Delivery-Plus0_delivery-plus", "0d2fa8a27090beecd39d16472a1412dcf64df775", "Delivery-Plus0/delivery-plus"),
}

V1_LABELS_SHA256 = "66bff6ed972710a8366cc4dbb32a4bb4e5fc418390822b4524997570b2db6c18"

def git_head(path: Path) -> str:
    return subprocess.check_output(
        ["git", "-C", str(path), "rev-parse", "HEAD"], text=True
    ).strip()

def evidence(repo_dir: Path, rel: str, start: int, end: int, supports: str) -> dict[str, Any]:
    path = repo_dir / rel
    if not path.is_file():
        raise FileNotFoundError(f"Required evidence file missing: {path}")
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if start < 1 or end < start or end > len(lines):
        raise ValueError(f"Invalid evidence range {rel}:{start}-{end} (file has {len(lines)} lines)")
    excerpt = "\n".join(f"{n}: {lines[n-1]}" for n in range(start, end + 1))
    return {
        "path": rel.replace("\\", "/"),
        "start_line": start,
        "end_line": end,
        "excerpt": excerpt,
        "supports": supports,
    }

def base(case_id: str, key: str, service_path: str, service_type: str,
         service_value: str | None, port_state: str, port_value: int | None,
         port_kinds: list[str], ev: list[dict[str, Any]], action: str,
         rationale: str, notes: str = "") -> dict[str, Any]:
    return {
        "case_id": case_id,
        "annotation_status": "draft_pending_human_review",
        "source_type": "real_repository",
        "repository": REPOS[key][2],
        "commit_sha": REPOS[key][1],
        "service_path": service_path,
        "decision": {
            "service_type": service_type,
            "service_type_value": service_value,
            "port": port_state,
            "port_value": port_value,
            "port_evidence_kind": port_kinds,
        },
        "evidence": ev,
        "should_call_llm": action == "ask_llm",
        "expected_action": action,
        "rationale": rationale,
        "annotator_notes": notes,
    }

def main() -> None:
    dirs: dict[str, Path] = {}
    labels_path = ROOT / "eval" / "labels.yaml"
    if not labels_path.is_file():
        raise FileNotFoundError(f"Original v1 labels file not found: {labels_path}")
    labels_sha = hashlib.sha256(labels_path.read_bytes()).hexdigest()
    if labels_sha != V1_LABELS_SHA256:
        raise RuntimeError(
            "v1 labels SHA-256 mismatch; refusing to proceed: "
            f"expected {V1_LABELS_SHA256}, got {labels_sha}"
        )

    for key, (dirname, expected_sha, _repo_slug) in REPOS.items():
        repo_dir = CLONES / dirname
        if not repo_dir.is_dir():
            raise FileNotFoundError(f"Missing candidate clone: {repo_dir}")
        actual = git_head(repo_dir)
        if actual != expected_sha:
            raise RuntimeError(
                f"Commit mismatch for {key}: expected {expected_sha}, got {actual}"
            )
        dirs[key] = repo_dir

    cases: list[dict[str, Any]] = []

    # Voting worker: executable worker, no inbound listener in Program.cs.
    r = dirs["voting"]
    cases.append(base(
        "V2-REAL-001", "voting", "worker", "known", "worker",
        "not_applicable", None, ["not_applicable"],
        [
            evidence(r, "worker/Worker.csproj", 1, 5, "service_type"),
            evidence(r, "worker/Dockerfile", 25, 28, "deployment_role"),
            evidence(r, "worker/Program.cs", 15, 21, "deployment_role"),
            evidence(r, "worker/Program.cs", 40, 60, "deployment_role"),
        ],
        "accept_deterministic",
        "The project is an executable background worker that consumes Redis messages and updates the database; the inspected entry point does not establish an inbound application listener.",
        "System.Net/Sockets imports alone are not evidence of an inbound listener. Port not applicable means no inbound application listener is established for this worker case."
    ))

    # MDN beginner HTML site.
    r = dirs["mdn_html"]
    cases.append(base(
        "V2-REAL-002", "mdn_html", ".", "known", "static_site",
        "not_applicable", None, ["not_applicable"],
        [evidence(r, "index.html", 1, 25, "service_type")],
        "accept_deterministic",
        "The pinned repository evidence is a static HTML page with no application runtime or listener configuration in the inspected entry page.",
        "Hosting infrastructure may expose a network port; this annotation concerns an application listener defined by the repository."
    ))

    # MDN todo React: static build and GitHub Pages base; dev port is not production port.
    r = dirs["mdn_todo"]
    cases.append(base(
        "V2-REAL-003", "mdn_todo", ".", "known", "static_site",
        "not_applicable", None, ["not_applicable"],
        [
            evidence(r, "package.json", 5, 11, "deployment_role"),
            evidence(r, "package.json", 26, 26, "service_type"),
            evidence(r, "vite.config.js", 5, 8, "deployment_role"),
        ],
        "accept_deterministic",
        "The repository defines a Vite static build and a GitHub Pages homepage/base path. The explicit port 3000 is for the development server only, not the deployed static site.",
        "Do not annotate Vite's development port as the production site's listener port."
    ))

    # Spring Petclinic. Framework default is a draft inference, clearly flagged for review.
    r = dirs["spring"]
    cases.append(base(
        "V2-REAL-004", "spring", ".", "known", "http",
        "known", 8080, ["framework_default"],
        [
            evidence(r, "pom.xml", 5, 9, "service_type"),
            evidence(r, "pom.xml", 61, 65, "service_type"),
            evidence(r, "src/main/resources/application.properties", 1, 29, "port"),
            evidence(r, "src/main/java/org/springframework/samples/petclinic/PetClinicApplication.java", 28, 34, "deployment_role"),
        ],
        "accept_deterministic",
        "Spring Boot WebMVC application with no server.port override in the inspected application properties; 8080 is the Spring Boot framework default.",
        "Framework-default value must be checked against the official documentation for the pinned Spring Boot version before promotion from draft. Repository evidence establishes framework and absence of a visible override, not the numeric default itself."
    ))

    # Vercel Commerce. Next.js default is a draft inference pending framework-doc check.
    r = dirs["vercel"]
    cases.append(base(
        "V2-REAL-005", "vercel", ".", "known", "http",
        "known", 3000, ["framework_default"],
        [
            evidence(r, "package.json", 3, 9, "deployment_role"),
            evidence(r, "package.json", 16, 16, "service_type"),
            evidence(r, "next.config.ts", 1, 17, "deployment_role"),
            evidence(r, ".env.example", 1, 5, "port"),
        ],
        "accept_deterministic",
        "The repository uses Next.js with dev and start scripts and no port override in the inspected configuration; 3000 is the Next.js default.",
        "Framework-default value must be checked against official documentation matching Next.js 15.6.0-canary.60 before promotion from draft. Repository evidence establishes framework and launch scripts, not the numeric default itself."
    ))

    # Delivery Plus root: explicit negative-control case, not a deployable service.
    r = dirs["delivery"]
    cases.append(base(
        "V2-REAL-006", "delivery", ".", "not_applicable", None,
        "not_applicable", None, ["not_applicable"],
        [
            evidence(r, "Dockerfile", 28, 43, "deployment_role"),
            evidence(r, "docker-compose.yml", 92, 100, "deployment_role"),
        ],
        "skip",
        "The root Dockerfile is parameterized by SERVICE_NAME and builds/runs a selected workspace service; the repository root is not one independently deployable application service.",
        "Negative-control/filtering case. The Compose file also contains infrastructure services; do not count those as application services in the 12-service set."
    ))

    # Delivery Plus 12 deployable services. Line ranges are verified dynamically
    # against the pinned checkout; excerpts are read verbatim from those files.
    delivery_services = [
        ("api-gateway", 99, 147, 3000, 92, 100),
        ("auth-service", 53, 33, 3001, 142, 160),
        ("user-service", 33, 33, 3002, 164, 182),
        ("restaurant-service", 22, 26, 3003, 189, 207),
        ("menu-service", 23, 26, 3004, 211, 232),
        ("cart-service", 22, 26, 3005, 236, 254),
        ("order-service", 34, 26, 3006, 258, 287),
        ("payment-service", 80, 34, 3007, 291, 317),
        ("delivery-service", 38, 26, 3008, 321, 351),
        ("driver-service", 30, 26, 3009, 355, 375),
        ("tracking-service", 32, 26, 3010, 379, 404),
        ("notification-service", 20, 26, 3011, 408, 430),
    ]
    for i, (service, config_line, listen_line, port, compose_start, compose_end) in enumerate(delivery_services, 1):
        config_path = f"services/{service}/src/config/app-config.ts"
        main_path = f"services/{service}/src/main.ts"
        # API Gateway keeps its port assignment and listener in main.ts.
        if service == "api-gateway":
            ev = [
                evidence(r, main_path, 97, 99, "port"),
                evidence(r, main_path, 145, 147, "port"),
                evidence(r, "docker-compose.yml", 92, 100, "deployment_role"),
            ]
            kinds = ["listener_binding", "environment_default"]
        else:
            ev = [
                evidence(r, config_path, config_line, config_line, "port"),
                evidence(r, main_path, listen_line, listen_line, "port"),
                evidence(r, "docker-compose.yml", compose_start, compose_end, "deployment_role"),
            ]
            kinds = ["listener_binding", "environment_default"]
        cases.append(base(
            f"V2-REAL-006-{i:02d}", "delivery", f"services/{service}/",
            "known", "http", "known", port, kinds, ev,
            "accept_deterministic",
            f"{service} has a concrete application listener and an environment-overridable default port of {port}.",
            "The numeric value is a default, not an immutable runtime value: PORT can override it. Compose excerpts are included to ground service identity; host port publication must be annotated separately from the internal listener port."
        ))

    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://cloudpilot.invalid/schemas/benchmark-v2-annotation.schema.json",
        "title": "CloudPilot benchmark v2 draft annotation",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "case_id", "annotation_status", "source_type", "repository",
            "commit_sha", "service_path", "decision", "evidence",
            "should_call_llm", "expected_action", "rationale"
        ],
        "properties": {
            "case_id": {"type": "string", "minLength": 1},
            "annotation_status": {"const": "draft_pending_human_review"},
            "source_type": {"enum": ["real_repository", "synthetic_fixture"]},
            "repository": {"type": "string", "minLength": 1},
            "commit_sha": {"type": "string", "pattern": "^[0-9a-f]{40}$"},
            "service_path": {"type": "string", "minLength": 1},
            "decision": {
                "type": "object", "additionalProperties": False,
                "required": ["service_type", "service_type_value", "port", "port_value", "port_evidence_kind"],
                "properties": {
                    "service_type": {"enum": ["known", "uncertain", "missing", "not_applicable"]},
                    "service_type_value": {"type": ["string", "null"], "enum": ["http", "worker", "static_site", "unknown", None]},
                    "port": {"enum": ["known", "uncertain", "missing", "not_applicable"]},
                    "port_value": {"type": ["integer", "null"], "minimum": 1, "maximum": 65535},
                    "port_evidence_kind": {
                        "type": "array", "uniqueItems": True, "minItems": 1,
                        "items": {"enum": ["listener_binding", "container_declaration", "framework_default", "environment_default", "none", "not_applicable"]}
                    }
                }
            },
            "evidence": {
                "type": "array", "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["path", "start_line", "end_line", "excerpt", "supports"],
                    "properties": {
                        "path": {"type": "string", "minLength": 1},
                        "start_line": {"type": "integer", "minimum": 1},
                        "end_line": {"type": "integer", "minimum": 1},
                        "excerpt": {"type": "string", "minLength": 1},
                        "supports": {"enum": ["service_type", "port", "negative_evidence", "deployment_role"]}
                    }
                }
            },
            "should_call_llm": {"type": "boolean"},
            "expected_action": {"enum": ["accept_deterministic", "ask_llm", "ask_user", "skip"]},
            "rationale": {"type": "string", "minLength": 1},
            "annotator_notes": {"type": "string"}
        },
        "allOf": [
            {
                "if": {"properties": {"expected_action": {"const": "ask_llm"}}, "required": ["expected_action"]},
                "then": {"properties": {"should_call_llm": {"const": True}}}
            },
            {
                "if": {"properties": {"expected_action": {"enum": ["accept_deterministic", "ask_user", "skip"]}}, "required": ["expected_action"]},
                "then": {"properties": {"should_call_llm": {"const": False}}}
            }
        ]
    }

    protocol = """# Benchmark v2 annotation protocol

## Status and separation
These records are draft annotations for human review, not ground truth. Benchmark v2 is a separate extension. Do not edit `eval/labels.yaml`, the v1 label file, or the v1 baseline. Preserve the original v1 repository set, labels, and commit pins byte-for-byte.

## Unit of annotation
One case represents one deployable application service at one immutable repository commit. Monorepo roots and infrastructure components are not application services. A root-level filtering/negative-control case may be retained separately when it tests whether a non-service should be skipped. Synthetic fixtures must be stored and reported separately from real repositories.

## Evidence
Every real-repository case must include the full 40-character commit SHA, service path, repository-relative evidence paths, exact line ranges, and excerpts extracted from the pinned checkout. Do not invent excerpts or infer missing source content. Recheck all paths and line ranges before adjudication.

## Decision states
- `known`: evidence establishes a value.
- `uncertain`: evidence is conflicting, indirect, or leaves multiple plausible values.
- `missing`: a required value cannot be established from available repository evidence.
- `not_applicable`: the concept does not apply to this service/case.

## Port evidence kinds
`listener_binding` means application code binds a concrete listener.
`container_declaration` means a container-level declaration such as Docker EXPOSE; it does not prove an application listener.
`framework_default` means a documented framework default, with framework/version recorded in annotator notes and checked against authoritative documentation.
`environment_default` means launch/configuration code supplies a fallback that an environment variable may override.
`none` means no relevant port evidence exists.
`not_applicable` means there is no application listener concept for this case.

Multiple evidence kinds may be recorded together. `none` and `not_applicable` are exclusive and must not be combined with other kinds. Distinguish internal listener ports from host-published Compose ports. A development-server port is not automatically the production port of a static site.

## Expected action
- `accept_deterministic`: strong evidence supports the deterministic result; no model is needed.
- `ask_llm`: relevant repository evidence exists, but deterministic analysis cannot resolve it.
- `ask_user`: the missing decision depends on deployment intent or user-provided information.
- `skip`: the case is not a deployable service or the decision is not applicable.
`should_call_llm` must be true exactly when `expected_action` is `ask_llm`.

## Quality control
Have a second annotator review cases where practical. Reviewers verify commit pins, paths, line ranges, excerpts, service boundaries, and action labels. Adjudicate against source evidence, not model output. Keep a decision log. Do not score v2 until annotations are reviewed and approved. Report real repositories and synthetic fixtures as separate strata.

## Draft-specific cautions
The Spring Boot 8080 and Next.js 3000 values in this draft are framework-default hypotheses and require authoritative documentation checks matching the pinned framework versions before approval. Delivery Plus service ports are environment-overridable defaults; do not describe them as immutable runtime values. The API Gateway Compose mapping confirms host publication for 3000; absence of a mapping in the inspected Compose excerpt must not be interpreted as proof that a service is unreachable by every other means.
"""

    # Standard-library structural checks, plus source/commit checks above.
    ids = [c["case_id"] for c in cases]
    assert len(ids) == len(set(ids)), "Duplicate case_id"
    for c in cases:
        d = c["decision"]
        assert c["should_call_llm"] == (c["expected_action"] == "ask_llm")
        assert (d["port_evidence_kind"] == ["none"] or d["port_evidence_kind"] == ["not_applicable"]
                or all(k not in d["port_evidence_kind"] for k in ("none", "not_applicable")))
        assert len(c["commit_sha"]) == 40
        assert c["evidence"], f"No evidence for {c['case_id']}"
        for e in c["evidence"]:
            assert e["start_line"] <= e["end_line"]
            assert e["excerpt"].strip()

    (OUT / "annotation_schema_v2.json").write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
    (OUT / "annotations_real_draft_v2.json").write_text(json.dumps({
        "benchmark": "CloudPilot v2",
        "status": "draft_pending_human_review",
        "cases": cases,
    }, indent=2) + "\n", encoding="utf-8")
    (OUT / "ANNOTATION_PROTOCOL_v2.md").write_text(protocol, encoding="utf-8")

    # Separate draft register; preserve the original candidate_register.json.
    candidate_register = {
        "benchmark": "CloudPilot v2",
        "status": "draft_pending_human_review",
        "cases": [
            {
                "case_id": c["case_id"],
                "repository": c["repository"],
                "commit_sha": c["commit_sha"],
                "service_path": c["service_path"],
                "source_type": c["source_type"],
                "annotation_status": c["annotation_status"],
                "expected_action": c["expected_action"]
            }
            for c in cases
        ]
    }
    (OUT / "candidate_register_draft_v2.json").write_text(
        json.dumps(candidate_register, indent=2) + "\\n", encoding="utf-8"
    )

    report = {
        "status": "structural_checks_passed",
        "case_count": len(cases),
        "real_repository_case_count": len(cases),
        "v1_labels_sha256_verified": labels_sha,
        "synthetic_fixture_case_count": 0,
        "repositories_verified": {
            key: {"directory": REPOS[key][0], "repository": REPOS[key][2], "commit_sha": REPOS[key][1]}
            for key in REPOS
        },
        "case_ids": ids,
        "notes": [
            "Draft only; not approved ground truth.",
            "Spring Boot and Next.js framework defaults require authoritative documentation review.",
            "No synthetic fixtures are included.",
            "Original v1 labels SHA-256 was verified before generation.",
            "Original v1 labels and baseline were not modified."
        ]
    }
    (OUT / "draft_validation_report_v2.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"\nWrote v2 draft artifacts under: {OUT}")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
