"""Tests for ChromaDB VectorDB + Hybrid (BM25 + Dense RRF) Policy-RAG."""

from __future__ import annotations

from pathlib import Path

from cloudpilot_ai.aws.policy_rag import retrieve_policies
from cloudpilot_ai.aws.vector_rag import (
    FULL_POLICY_CORPUS,
    FULL_VALID_POLICY_IDS,
    ChromaPolicyVectorStore,
    retrieve_policies_hybrid,
)
from cloudpilot_ai.contracts import Component, ComponentType, WorkloadProfile


def test_chroma_vector_store_indexes_all_25_policies(tmp_path: Path) -> None:
    store = ChromaPolicyVectorStore(
        persist_dir=tmp_path / "chroma_db",
        collection_name="test_policies_25",
        embedding_backend="hashed_ngram",
    )
    assert len(store.corpus) == 25
    assert store.backend_used == "hashed_ngram"
    hits = store.query_vector("HIPAA healthcare patient data KMS encryption", top_k=4)
    ids = [d.policy_id for d, _ in hits]
    assert "COMP-HIPAA-01" in ids
    assert all(pid in FULL_VALID_POLICY_IDS for pid in ids)


def test_hybrid_rrf_retrieves_semantic_and_exact_policies() -> None:
    store = ChromaPolicyVectorStore(
        collection_name="test_hybrid_rrf",
        embedding_backend="hashed_ngram",
    )
    comps = [
        Component(id="api", type=ComponentType.ECS_SERVICE, rationale="api", config={}),
        Component(id="db", type=ComponentType.RDS, rationale="db", config={}),
    ]
    wp = WorkloadProfile(expected_users=100_000, availability_target=99.99)
    docs = retrieve_policies_hybrid(
        comps,
        workload_profile=wp,
        query="zero downtime blue green deployment with multi-region disaster recovery",
        top_k=4,
        mode="hybrid",
        store=store,
    )
    ids = {d.policy_id for d in docs}
    assert len(docs) == 4
    assert ids.issubset(FULL_VALID_POLICY_IDS)
    assert "DEPLOY-BG-01" in ids or "DR-MULTI-01" in ids


def test_policy_rag_backward_compat_and_hybrid_dispatch() -> None:
    comps = [Component(id="web", type=ComponentType.S3, rationale="static", config={})]
    bm25_docs = retrieve_policies(comps, query="static site cloudfront", top_k=3)
    assert len(bm25_docs) >= 1
    assert any(d.policy_id == "WAF-SEC-03" for d in bm25_docs)

    hybrid_docs = retrieve_policies(
        comps,
        query="cut NAT gateway egress charges with VPC endpoints",
        top_k=4,
        mode="hybrid",
    )
    assert len(hybrid_docs) == 4
    assert any(d.policy_id == "NET-NAT-01" for d in hybrid_docs)
    assert len(FULL_POLICY_CORPUS) == 25
