#!/usr/bin/env python3
"""Create a read-only inventory of existing V2 annotations for V3 planning."""
from __future__ import annotations
import argparse, json, csv
from pathlib import Path
def inventory(path: Path):
    data=json.loads(path.read_text())
    cases=data.get("cases",[])
    rows=[]
    for c in cases:
        decision=c.get("decision",{})
        rows.append({
            "case_id":c.get("case_id"),
            "repository":c.get("repository"),
            "commit_sha":c.get("commit_sha"),
            "service_path":c.get("service_path"),
            "service_type":decision.get("service_type_value"),
            "port":decision.get("port_value"),
            "port_state":decision.get("port"),
            "should_call_llm":c.get("should_call_llm"),
            "expected_action":c.get("expected_action"),
            "annotation_status":c.get("annotation_status"),
            "source_type":c.get("source_type"),
            "evidence_count":len(c.get("evidence",[])),
            "case_stratum":c.get("case_stratum"),
        })
    counts={}
    for r in rows:
        for key in ("repository","expected_action","annotation_status","service_type","port_state"):
            val=str(r.get(key))
            counts.setdefault(key,{})
            counts[key][val]=counts[key].get(val,0)+1
    return {"benchmark":data.get("benchmark"),"status":data.get("status"),"case_count":len(rows),"counts":counts,"cases":rows}
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("annotations",type=Path,nargs="?",default=Path("ai/eval/benchmark_v2/annotations_real_reviewed_v2.json"))
    ap.add_argument("--json-out",type=Path,default=Path("ai/eval/benchmark_v3/v2_inventory.json"))
    ap.add_argument("--csv-out",type=Path,default=Path("ai/eval/benchmark_v3/v2_inventory.csv"))
    a=ap.parse_args()
    result=inventory(a.annotations)
    a.json_out.parent.mkdir(parents=True,exist_ok=True)
    a.json_out.write_text(json.dumps(result,indent=2)+"\n")
    with a.csv_out.open("w",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=result["cases"][0].keys() if result["cases"] else [])
        writer.writeheader();writer.writerows(result["cases"])
    print(f"Cases: {result['case_count']}")
    print(f"JSON inventory: {a.json_out}")
    print(f"CSV inventory: {a.csv_out}")
    print(json.dumps(result["counts"],indent=2))
if __name__=="__main__": main()
