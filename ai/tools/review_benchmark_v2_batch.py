#!/usr/bin/env python3
import json
import re
import subprocess
from pathlib import Path

BASE = Path.cwd()
ANNOTATIONS = BASE / "eval/benchmark_v2/annotations_real_draft_v2.json"
CLONES = BASE / "eval/benchmark_clones"
OUTPUT = BASE / "eval/benchmark_v2/HUMAN_REVIEW_BATCH_REPORT.md"

PORT_RE = re.compile(
    r"server\.port|SERVER_PORT|process\.env\.PORT|"
    r"\bPORT\b|containerPort|targetPort|ports:|"
    r"\.listen\(|app\.listen|next dev|next start|"
    r"uvicorn|gunicorn|flask run|EXPOSE|"
    r"port\s*[:=]\s*\d+",
    re.IGNORECASE,
)

SKIP_DIRS = {
    ".git", "node_modules", ".next", "dist", "build",
    "target", "vendor", ".venv", "venv", "__pycache__",
}

TEXT_EXTS = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".json", ".yaml", ".yml",
    ".toml", ".ini", ".properties", ".xml", ".html", ".md", ".txt",
    ".dockerfile", ".conf", ".sh", ".env", ".gradle",
}

def walk_cases(obj):
    if isinstance(obj, dict):
        if isinstance(obj.get("case_id"), str) and obj["case_id"].startswith("V2-REAL-"):
            yield obj
        for value in obj.values():
            yield from walk_cases(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from walk_cases(value)

def run(cmd):
    try:
        return subprocess.run(
            cmd, capture_output=True, text=True, timeout=30
        )
    except Exception as exc:
        return None, str(exc)

def clone_dir(repo_name):
    return CLONES / repo_name.replace("/", "_")

def safe_file(repo, relpath):
    path = (repo / relpath).resolve()
    try:
        path.relative_to(repo.resolve())
    except ValueError:
        return None
    return path

def read_excerpt(repo, evidence):
    path = safe_file(repo, evidence.get("path", ""))
    if not path or not path.is_file():
        return "[FILE NOT FOUND]"
    try:
        lines = path.read_text(errors="replace").splitlines()
        start = max(1, int(evidence.get("start_line", 1)))
        end = min(len(lines), int(evidence.get("end_line", start)))
        return "\n".join(
            f"{i}: {lines[i-1]}" for i in range(start, end+1)
        )
    except Exception as exc:
        return f"[ERROR READING FILE: {exc}]"

def source_search(repo, service_path):
    root = safe_file(repo, service_path or ".")
    if not root or not root.exists():
        return ["[SERVICE PATH NOT FOUND]"]

    matches = []
    files_scanned = 0

    candidates = [root] if root.is_file() else root.rglob("*")
    for path in candidates:
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.suffix.lower() not in TEXT_EXTS and path.name not in {
            "Dockerfile", "docker-compose.yml", "compose.yaml",
            "compose.yml", ".env"
        }:
            continue

        files_scanned += 1
        try:
            text = path.read_text(errors="replace")
        except Exception:
            continue

        for line_no, line in enumerate(text.splitlines(), 1):
            if PORT_RE.search(line):
                relative = path.relative_to(repo)
                matches.append(f"{relative}:{line_no}: {line.strip()[:240]}")
                if len(matches) >= 120:
                    matches.append("[MATCH LIMIT REACHED]")
                    return matches

    if not matches:
        matches.append("[NO MATCHES FOUND BY SEARCH PATTERN]")
    return matches

def main():
    data = json.loads(ANNOTATIONS.read_text())
    cases = sorted(
        walk_cases(data),
        key=lambda x: x.get("case_id", "")
    )

    lines = [
        "# Benchmark v2 — Consolidated Human Review Report",
        "",
        f"Cases found: **{len(cases)}**",
        "",
        "> This report is evidence gathering only. It does not approve or modify annotations.",
        "",
        "## Summary",
        "",
        "| Case | Repository | Commit | SHA check | Draft labels | Status |",
        "|---|---|---|---|---|---|",
    ]

    records = []
    for case in cases:
        repo_name = case.get("repository", "")
        repo = clone_dir(repo_name)
        expected = case.get("commit_sha", "")
        service_path = case.get("service_path", ".")

        if repo.exists():
            p = subprocess.run(
                ["git", "-C", str(repo), "rev-parse", "HEAD"],
                capture_output=True, text=True
            )
            actual = p.stdout.strip() if p.returncode == 0 else "GIT_ERROR"
        else:
            actual = "CLONE_MISSING"

        sha_ok = actual == expected
        labels = case.get("decision", {})
        label_summary = (
            f"type={labels.get('service_type_value', '?')}; "
            f"port={labels.get('port_value', '?')}; "
            f"LLM={case.get('should_call_llm', '?')}; "
            f"action={case.get('expected_action', '?')}"
        )

        lines.append(
            f"| {case.get('case_id')} | `{repo_name}` | "
            f"`{expected[:10]}` | {'PASS' if sha_ok else 'FAIL'} | "
            f"{label_summary} | `{case.get('annotation_status', '?')}` |"
        )
        records.append((case, repo, actual, sha_ok))

    lines += ["", "## Detailed case review", ""]

    for case, repo, actual, sha_ok in records:
        lines += [
            f"### {case.get('case_id')} — {case.get('repository')}",
            "",
            f"- **Pinned SHA:** `{case.get('commit_sha')}`",
            f"- **Actual SHA:** `{actual}`",
            f"- **SHA match:** {'PASS' if sha_ok else 'FAIL — investigate' }",
            f"- **Service path:** `{case.get('service_path', '.')}`",
            f"- **Review status:** `{case.get('annotation_status', 'unknown')}`",
            "",
            "#### Draft decision",
            "",
            "```json",
            json.dumps(case.get("decision", {}), indent=2),
            "```",
            "",
            f"- **should_call_llm:** `{case.get('should_call_llm')}`",
            f"- **expected_action:** `{case.get('expected_action')}`",
            f"- **Rationale:** {case.get('rationale', '')}",
            f"- **Annotator notes:** {case.get('annotator_notes', '')}",
            "",
            "#### Existing evidence",
            "",
        ]

        evidence = case.get("evidence", [])
        if not evidence:
            lines.append("[NO EVIDENCE ENTRIES]")
        for item in evidence:
            lines += [
                f"**{item.get('path')} — lines "
                f"{item.get('start_line')}–{item.get('end_line')}**",
                f"- Supports: `{item.get('supports')}`",
                "```text",
                read_excerpt(repo, item) if repo.exists()
                else "[REPOSITORY CLONE MISSING]",
                "```",
                "",
            ]

        lines += ["#### Automated source search", "", "```text"]
        if repo.exists():
            lines.extend(source_search(repo, case.get("service_path", ".")))
        else:
            lines.append("[REPOSITORY CLONE MISSING]")
        lines += ["```", "", "---", ""]

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text("\n".join(lines))
    print(f"Cases processed: {len(cases)}")
    print(f"Report written: {OUTPUT}")
    print("No annotation files were modified.")

if __name__ == "__main__":
    main()
