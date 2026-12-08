#!/usr/bin/env python3
"""Benchmark BM25 vs. ChromaDB Vector-Only vs. Hybrid RRF on 16 architectural/semantic queries."""

from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cloudpilot_ai.aws.vector_rag import (  # noqa: E402
    FULL_POLICY_CORPUS,
    ChromaPolicyVectorStore,
    retrieve_policies_hybrid,
)
from cloudpilot_ai.contracts import Component, ComponentType, WorkloadProfile  # noqa: E402

SCENARIOS: list[dict[str, Any]] = [
    {
        "id": "S01",
        "query": "medical hospital electronic health records strict privacy compliance",
        "components": [
            Component(id="ehr-api", type=ComponentType.ECS_SERVICE, rationale="eval", config={})
        ],
        "expected": {"COMP-HIPAA-01", "WAF-SEC-01"},
    },
    {
        "id": "S02",
        "query": "credit card checkout billing platform network isolation firewall",
        "components": [Component(id="pay", type=ComponentType.ALB, rationale="eval", config={})],
        "expected": {"COMP-PCI-01", "NET-WAF-01"},
    },
    {
        "id": "S03",
        "query": "enterprise SaaS audit readiness threat detection immutable logs",
        "components": [
            Component(id="saas", type=ComponentType.CLOUDWATCH, rationale="eval", config={})
        ],
        "expected": {"COMP-SOC2-01", "WAF-OPS-01"},
    },
    {
        "id": "S04",
        "query": "survive full AWS region outage with automatic global database failover",
        "components": [Component(id="core", type=ComponentType.RDS, rationale="eval", config={})],
        "expected": {"DR-MULTI-01", "WAF-REL-01"},
    },
    {
        "id": "S05",
        "query": "stop bot floods SQL injection and layer-7 DDoS at the edge",
        "components": [
            Component(id="edge", type=ComponentType.CLOUDFRONT, rationale="eval", config={})
        ],
        "expected": {"NET-WAF-01"},
    },
    {
        "id": "S06",
        "query": "reduce expensive private subnet data transfer bills to object storage",
        "components": [Component(id="net", type=ComponentType.VPC, rationale="eval", config={})],
        "expected": {"NET-NAT-01"},
    },
    {
        "id": "S07",
        "query": "kubernetes cluster workload identity and dynamic node scaling",
        "components": [
            Component(id="k8s", type=ComponentType.ECS_SERVICE, rationale="eval", config={})
        ],
        "expected": {"K8S-EKS-01"},
    },
    {
        "id": "S08",
        "query": "buffer sudden spikes in background jobs with dead letter retries",
        "components": [Component(id="jobs", type=ComponentType.SQS, rationale="eval", config={})],
        "expected": {"DATA-EVT-01"},
    },
    {
        "id": "S09",
        "query": "speed up slow database reads using in-memory key-value expiration",
        "components": [
            Component(id="cache", type=ComponentType.ELASTICACHE, rationale="eval", config={})
        ],
        "expected": {"DATA-CACHE-01", "WAF-PERF-01"},
    },
    {
        "id": "S10",
        "query": "release new container versions gradually with automatic rollback and no downtime",
        "components": [
            Component(id="api", type=ComponentType.ECS_SERVICE, rationale="eval", config={})
        ],
        "expected": {"DEPLOY-BG-01"},
    },
    {
        "id": "S11",
        "query": "lower container compute spend using ARM chips and interruptible capacity",
        "components": [
            Component(id="worker", type=ComponentType.ECS_SERVICE, rationale="eval", config={})
        ],
        "expected": {"COST-SPOT-01"},
    },
    {
        "id": "S12",
        "query": "serve generative AI chat endpoints safely under token rate limits",
        "components": [
            Component(id="ai", type=ComponentType.ECS_SERVICE, rationale="eval", config={})
        ],
        "expected": {"AI-LLM-01"},
    },
    {
        "id": "S13",
        "query": "small startup webhook backend with 200 users minimize idle server spend",
        "components": [
            Component(id="hook", type=ComponentType.LAMBDA, rationale="eval", config={})
        ],
        "workload": WorkloadProfile(expected_users=200),
        "expected": {"WAF-COST-01", "SLS-CMP-01"},
    },
    {
        "id": "S14",
        "query": "host React SPA bundle privately behind CDN without public bucket access",
        "components": [Component(id="web", type=ComponentType.S3, rationale="eval", config={})],
        "expected": {"WAF-SEC-03", "FW-JS-01"},
    },
    {
        "id": "S15",
        "query": "avoid hardcoded passwords in containers and inject credentials securely",
        "components": [
            Component(id="sec", type=ComponentType.SECRETS_MANAGER, rationale="eval", config={})
        ],
        "expected": {"WAF-SEC-02"},
    },
    {
        "id": "S16",
        "query": "Spring Boot Java microservice avoiding Lambda cold start latency",
        "components": [
            Component(id="java", type=ComponentType.ECS_SERVICE, rationale="eval", config={})
        ],
        "expected": {"FW-JVM-01"},
    },
]


def _ndcg_at_k(retrieved: list[str], expected: set[str], k: int) -> float:
    dcg = sum(1.0 / math.log2(i + 2) for i, pid in enumerate(retrieved[:k]) if pid in expected)
    ideal_hits = min(len(expected), k)
    idcg = sum(1.0 / math.log2(i + 2) for i in range(ideal_hits))
    return (dcg / idcg) if idcg > 0 else 0.0


def main() -> int:
    use_neural = "--neural" in sys.argv
    store = ChromaPolicyVectorStore(
        corpus=FULL_POLICY_CORPUS,
        collection_name="bench_hybrid_rag_v1",
        embedding_backend="sentence_transformers" if use_neural else "hashed_ngram",
    )
    results: dict[str, Any] = {
        "corpus_size": len(FULL_POLICY_CORPUS),
        "n_scenarios": len(SCENARIOS),
        "vector_db": "chromadb",
        "embedding_backend": store.backend_used,
        "modes": {},
    }

    for mode in ("bm25", "vector", "hybrid"):
        recalls, precs, mrrs, ndcgs, lats = [], [], [], [], []
        for sc in SCENARIOS:
            t0 = time.monotonic()
            docs = retrieve_policies_hybrid(
                sc["components"],
                workload_profile=sc.get("workload"),
                query=sc["query"],
                top_k=4,
                mode=mode,  # type: ignore[arg-type]
                store=store,
            )
            lats.append((time.monotonic() - t0) * 1000.0)
            ids = [d.policy_id for d in docs]
            exp = sc["expected"]
            hits = sum(1 for pid in ids if pid in exp)
            recalls.append(hits / len(exp))
            precs.append(hits / len(ids) if ids else 0.0)
            rr = 0.0
            for idx, pid in enumerate(ids, start=1):
                if pid in exp:
                    rr = 1.0 / idx
                    break
            mrrs.append(rr)
            ndcgs.append(_ndcg_at_k(ids, exp, 4))

        results["modes"][mode] = {
            "recall_at_4": round(sum(recalls) / len(recalls), 4),
            "precision_at_4": round(sum(precs) / len(precs), 4),
            "mrr": round(sum(mrrs) / len(mrrs), 4),
            "ndcg_at_4": round(sum(ndcgs) / len(ndcgs), 4),
            "mean_latency_ms": round(sum(lats) / len(lats), 2),
        }

    out_path = ROOT / "eval" / "research_audit" / "hybrid_rag_comparison.json"
    out_path.write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
