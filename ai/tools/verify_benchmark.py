#!/usr/bin/env python3
"""Fail-fast verification of all v1 benchmark clones against immutable SHA manifest."""
from __future__ import annotations
import json, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "eval" / "benchmark_v2" / "benchmark_v1_commits.json"
CLONES = ROOT / "eval" / "benchmark_clones"

def main() -> int:
    if not MANIFEST.is_file():
        print(f"ERROR: missing pin manifest: {MANIFEST}", file=sys.stderr)
        return 2
    pins = json.loads(MANIFEST.read_text())["repositories"]
    missing, mismatches = [], []
    verified = []
    for repo, expected in pins.items():
        owner, name = repo.split("/", 1)
        clone = CLONES / f"{owner}_{name}"
        if not clone.is_dir():
            missing.append(repo)
            continue
        try:
            actual = subprocess.check_output(
                ["git", "-C", str(clone), "rev-parse", "HEAD"],
                text=True, stderr=subprocess.STDOUT
            ).strip()
        except subprocess.CalledProcessError as exc:
            mismatches.append((repo, "not a valid git checkout", expected))
            continue
        if actual != expected:
            mismatches.append((repo, actual, expected))
        else:
            verified.append(repo)
    print(f"Expected repositories: {len(pins)}")
    print(f"Verified pinned commits: {len(verified)}")
    if missing:
        print("MISSING CLONES:")
        for repo in missing: print(f"  - {repo}")
    if mismatches:
        print("COMMIT MISMATCHES:")
        for repo, actual, expected in mismatches:
            print(f"  - {repo}: actual={actual}; expected={expected}")
    if missing or mismatches or len(verified) != len(pins):
        print("RESULT: FAIL")
        return 1
    print("RESULT: PASS")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
