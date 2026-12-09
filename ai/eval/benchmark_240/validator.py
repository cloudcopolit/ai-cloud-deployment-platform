#!/usr/bin/env python3
"""Validator for CloudPilot-Bench-240: enforces schema and zero family-level split leakage."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

REQUIRED_FIELDS = {
    "case_id",
    "family_id",
    "category",
    "split",
    "files",
    "expected_rules",
    "expected_service_type",
    "expected_port",
    "expected_abstain",
    "rationale",
}
ALLOWED_SPLITS = {"development", "validation", "test"}
ALLOWED_CATEGORIES = {f"C{i}" for i in range(1, 11)}


def validate_cases(records: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    seen_ids: set[str] = set()
    family_splits: dict[str, set[str]] = {}

    for idx, rec in enumerate(records, start=1):
        missing = REQUIRED_FIELDS - rec.keys()
        if missing:
            errors.append(f"line {idx}: missing {sorted(missing)}")
        cid = str(rec.get("case_id") or "")
        if cid in seen_ids:
            errors.append(f"line {idx}: duplicate case_id {cid!r}")
        seen_ids.add(cid)
        if rec.get("split") not in ALLOWED_SPLITS:
            errors.append(f"line {idx}: invalid split {rec.get('split')!r}")
        if rec.get("category") not in ALLOWED_CATEGORIES:
            errors.append(f"line {idx}: invalid category {rec.get('category')!r}")
        if not isinstance(rec.get("files"), dict) or not rec["files"]:
            errors.append(f"line {idx}: files must be a non-empty dict")
        fam = str(rec.get("family_id") or "")
        sp = str(rec.get("split") or "")
        if fam and sp:
            family_splits.setdefault(fam, set()).add(sp)

    for fam, splits in sorted(family_splits.items()):
        if len(splits) > 1:
            errors.append(f"family leakage: {fam!r} appears in splits {sorted(splits)}")
    return errors


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("cases_240.jsonl")
    records = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    errs = validate_cases(records)
    print(json.dumps({"total": len(records), "valid": not errs, "errors": errs}, indent=2))
    return 0 if not errs else 1


if __name__ == "__main__":
    raise SystemExit(main())
