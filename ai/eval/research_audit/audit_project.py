#!/usr/bin/env python3
"""Audit pinned V1 repositories and V2 freeze/review artifact consistency."""
from __future__ import annotations
import argparse, hashlib, json, subprocess
from pathlib import Path
import yaml


def sha256(path: Path) -> str:
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024), b''): h.update(chunk)
    return h.hexdigest()


def git_head(repo: Path) -> str | None:
    try: return subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True,stderr=subprocess.DEVNULL).strip()
    except Exception: return None


def audit(project: Path) -> dict:
    eval_dir=project/'eval'; clone_dir=eval_dir/'benchmark_clones'; v2=eval_dir/'benchmark_v2'
    labels=yaml.safe_load((eval_dir/'labels.yaml').read_text())['repositories']
    pinned=json.loads((v2/'benchmark_v1_commits.json').read_text())['repositories']
    repos=[]
    for full,label in labels.items():
        owner,name=full.split('/'); path=clone_dir/f'{owner}_{name}'; actual=git_head(path) if path.exists() else None; expected=pinned.get(full)
        service_paths=[]
        for svc in label.get('services',[]):
            p=path/svc['path']
            service_paths.append({'path':svc['path'],'exists':p.exists(),'is_directory':p.is_dir()})
        repos.append({'repository':full,'expected_commit':expected,'actual_commit':actual,'commit_match':bool(actual and expected and actual==expected),'clone_present':path.exists(),'service_paths':service_paths})
    manifest=json.loads((v2/'benchmark_v2_freeze_manifest.json').read_text())
    artifacts=[]
    for rel, expected in manifest.get('artifacts',{}).items():
        p=v2/rel
        actual=sha256(p) if p.exists() else None
        artifacts.append({'path':rel,'exists':p.exists(),'expected_sha256':expected,'actual_sha256':actual,'verified':bool(expected and actual and expected==actual)})
    annotations=json.loads((v2/'annotations_real_reviewed_v2.json').read_text())
    decisions=json.loads((v2/'human_review_decisions_v2.json').read_text())
    case_status={c.get('case_id'):c.get('annotation_status') for c in annotations.get('cases',[])}
    decision_ids={d.get('case_id') for d in decisions.get('decisions',[])}
    statuses={s:sum(v==s for v in case_status.values()) for s in set(case_status.values())}
    v2_review={'case_count_annotation':len(case_status),'case_count_decisions':len(decision_ids),'decision_ids_missing_annotation':sorted(decision_ids-set(case_status)),'annotation_ids_missing_decision':sorted(set(case_status)-decision_ids),'annotation_status_counts':statuses,'top_level_status':annotations.get('status'),'decision_review_status':decisions.get('review_status'),'decision_counts':decisions.get('decision_counts')}
    return {'project_root':str(project),'v1_repository_count':len(repos),'v1_repositories':repos,'v1_commit_match_count':sum(r['commit_match'] for r in repos),'v1_missing_or_mismatched':[r for r in repos if not r['commit_match']],'v2_freeze_manifest':manifest,'v2_artifact_verification':artifacts,'v2_review_consistency':v2_review,'delivery_driver_port_semantics':{'delivery_env_example_port':3009,'delivery_application_fallback_port':3008,'driver_env_example_port':3008,'driver_application_fallback_port':3009,'finding':'The benchmark label comment says ports are sourced from .env.example, while the application fallback defaults are reversed. Port ground truth must define its target semantics before changing labels.'}}


def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--project-root',type=Path,default=Path(__file__).resolve().parents[2]); ap.add_argument('--out',type=Path); args=ap.parse_args()
    result=audit(args.project_root.resolve()); text=json.dumps(result,indent=2)+'\n'
    out=args.out or args.project_root/'eval/research_audit/project_audit.json'; out.parent.mkdir(parents=True,exist_ok=True); out.write_text(text)
    print(f"Audited {result['v1_repository_count']} V1 repos; pinned HEAD matches: {result['v1_commit_match_count']}")
    print(f"V2 review status counts: {result['v2_review_consistency']['annotation_status_counts']}")
    print(f"Audit JSON: {out}")

if __name__=='__main__': main()
