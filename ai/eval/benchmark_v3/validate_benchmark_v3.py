#!/usr/bin/env python3
"""Validate a proposed CloudPilot V3 benchmark JSONL without changing it."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path

REQUIRED = {
    "case_id", "repository", "commit_sha", "service_path", "task",
    "split", "gold", "gold_evidence", "annotation_status",
}
ALLOWED_SPLITS = {"development", "validation", "test"}
ALLOWED_STATUS = {"draft", "independently_annotated", "adjudicated", "frozen"}
TASKS = {"service_type", "port"}
def validate(records: list[dict]) -> list[str]:
    errors=[]
    seen=set()
    repo_splits={}
    for i,r in enumerate(records,1):
        prefix=f"line {i}"
        missing=REQUIRED-r.keys()
        if missing: errors.append(f"{prefix}: missing fields {sorted(missing)}")
        cid=r.get("case_id")
        if cid in seen: errors.append(f"{prefix}: duplicate case_id {cid!r}")
        seen.add(cid)
        if r.get("task") not in TASKS: errors.append(f"{prefix}: unsupported task {r.get('task')!r}")
        if r.get("split") not in ALLOWED_SPLITS: errors.append(f"{prefix}: invalid split {r.get('split')!r}")
        if r.get("annotation_status") not in ALLOWED_STATUS: errors.append(f"{prefix}: invalid annotation_status")
        repo=r.get("repository")
        split=r.get("split")
        if repo and split:
            repo_splits.setdefault(repo,set()).add(split)
        evidence=r.get("gold_evidence")
        if not isinstance(evidence,list): errors.append(f"{prefix}: gold_evidence must be a list")
        else:
            for j,e in enumerate(evidence):
                if not isinstance(e,dict): errors.append(f"{prefix}: evidence[{j}] must be an object"); continue
                for field in ("path","start_line","end_line","rationale"):
                    if field not in e: errors.append(f"{prefix}: evidence[{j}] missing {field}")
                if isinstance(e.get("start_line"),int) and isinstance(e.get("end_line"),int) and e["start_line"]>e["end_line"]:
                    errors.append(f"{prefix}: evidence[{j}] start_line > end_line")
        if r.get("annotation_status") in {"adjudicated","frozen"}:
            if not r.get("annotator_ids"): errors.append(f"{prefix}: adjudicated/frozen case needs annotator_ids")
            if not r.get("adjudication_rationale"): errors.append(f"{prefix}: adjudicated/frozen case needs adjudication_rationale")
            if not evidence: errors.append(f"{prefix}: adjudicated/frozen case needs evidence")
    for repo,splits in repo_splits.items():
        if len(splits)>1: errors.append(f"repository leakage: {repo} appears in splits {sorted(splits)}")
    return errors
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("jsonl",type=Path)
    ap.add_argument("--report",type=Path)
    args=ap.parse_args()
    records=[]
    for line_no,line in enumerate(args.jsonl.read_text().splitlines(),1):
        if not line.strip(): continue
        try: records.append(json.loads(line))
        except json.JSONDecodeError as e:
            print(f"line {line_no}: invalid JSON: {e}",file=sys.stderr); return 2
    errors=validate(records)
    report={"record_count":len(records),"repository_count":len({r.get("repository") for r in records}),"split_counts":{},"errors":errors,"valid":not errors}
    for r in records: report["split_counts"][r.get("split")]=report["split_counts"].get(r.get("split"),0)+1
    rendered=json.dumps(report,indent=2)
    if args.report: args.report.write_text(rendered+"\n")
    print(rendered)
    return 0 if not errors else 1
if __name__=="__main__": raise SystemExit(main())
