"""ChromaDB VectorDB + Hybrid (BM25 + Dense RRF) Policy & Architecture RAG."""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any, Literal

from cloudpilot_ai.aws.policy_rag import POLICY_CORPUS, PolicyDoc
from cloudpilot_ai.contracts import Component, WorkloadProfile

# Extended enterprise architecture, compliance, DR, networking, and FinOps best practices
EXTENDED_POLICY_DOCS: tuple[PolicyDoc, ...] = (
    PolicyDoc(
        policy_id="COMP-HIPAA-01",
        pillar="Compliance",
        title="HIPAA PHI encryption, KMS CMK, and private audit isolation",
        tags=["hipaa", "healthcare", "phi", "kms", "encryption", "cloudtrail", "vpc", "rds"],
        guidance=(
            "For healthcare or patient-record workloads, enforce TLS 1.2+ in transit, customer-"
            "managed KMS encryption on RDS/S3/EBS, private-only data subnets, and CloudTrail "
            "audit logging with tamper-evident S3 retention."
        ),
        source_ref="AWS HIPAA Compliance Reference Architecture",
    ),
    PolicyDoc(
        policy_id="COMP-SOC2-01",
        pillar="Compliance",
        title="SOC 2 least-privilege IAM, GuardDuty, and continuous config audit",
        tags=["soc2", "compliance", "iam", "guardduty", "config", "audit", "cloudwatch"],
        guidance=(
            "Enforce least-privilege IAM roles with permission boundaries, enable AWS Config "
            "and GuardDuty threat detection, and ship immutable security logs to a dedicated "
            "audit account or locked S3 bucket."
        ),
        source_ref="AWS SOC 2 Security & Compliance Quick Start",
    ),
    PolicyDoc(
        policy_id="COMP-PCI-01",
        pillar="Compliance",
        title="PCI-DSS cardholder network segmentation and edge WAF",
        tags=["pci", "fintech", "payments", "waf", "vpc", "alb", "segmentation", "kms"],
        guidance=(
            "Isolate payment-processing services in dedicated private subnets with strict NACLs "
            "and security groups, front public endpoints with AWS WAF, and encrypt PAN data "
            "using KMS hardware-backed keys."
        ),
        source_ref="AWS PCI-DSS Standardized Architecture",
    ),
    PolicyDoc(
        policy_id="DR-MULTI-01",
        pillar="Reliability",
        title="Multi-region disaster recovery with Route 53 and Aurora Global DB",
        tags=["dr", "disaster_recovery", "multi_region", "route53", "aurora", "failover", "rpo"],
        guidance=(
            "For mission-critical RPO/RTO targets, deploy Aurora Global Database or DynamoDB "
            "Global Tables with Route 53 health-checked failover routing and warm-standby compute "
            "in a secondary AWS region."
        ),
        source_ref="AWS Well-Architected Reliability Pillar (REL13-BP02)",
    ),
    PolicyDoc(
        policy_id="NET-WAF-01",
        pillar="Security",
        title="Edge DDoS and OWASP protection with AWS WAF and CloudFront",
        tags=["waf", "ddos", "shield", "cloudfront", "alb", "owasp", "edge", "api_gateway"],
        guidance=(
            "Attach AWS WAF managed rule sets (OWASP Top 10, rate limiting) to CloudFront or "
            "internet-facing ALBs/API Gateways to block volumetric floods and injection attacks "
            "at the network edge."
        ),
        source_ref="AWS Best Practices for DDoS Resiliency",
    ),
    PolicyDoc(
        policy_id="NET-NAT-01",
        pillar="Cost Optimization",
        title="VPC Gateway and Interface Endpoints to cut NAT Gateway egress costs",
        tags=["vpc", "nat", "s3", "dynamodb", "ecr", "endpoint", "egress", "cost"],
        guidance=(
            "Attach free VPC Gateway Endpoints for S3 and DynamoDB and evaluate Interface "
            "Endpoints for ECR/Secrets Manager to eliminate per-GB NAT Gateway data processing "
            "charges in private subnets."
        ),
        source_ref="AWS Well-Architected Cost Optimization Pillar (COST06-BP04)",
    ),
    PolicyDoc(
        policy_id="K8S-EKS-01",
        pillar="Containers",
        title="Amazon EKS Pod Identity, Karpenter autoscaling, and non-root pods",
        tags=["eks", "kubernetes", "k8s", "irsa", "karpenter", "pod_identity", "containers"],
        guidance=(
            "Use EKS Pod Identity (or IRSA) instead of node-level IAM roles, enforce non-root "
            "readOnlyRootFilesystem securityContexts, and autoscale nodes with Karpenter."
        ),
        source_ref="AWS EKS Best Practices Guide (Security & Reliability)",
    ),
    PolicyDoc(
        policy_id="DATA-EVT-01",
        pillar="Reliability",
        title="Asynchronous decoupling with Amazon SQS, DLQ, and EventBridge",
        tags=["sqs", "dlq", "eventbridge", "queue", "async", "worker", "celery", "decoupling"],
        guidance=(
            "Decouple bursty background jobs and webhook consumers using SQS queues paired with "
            "Dead-Letter Queues (DLQs), visibility timeouts, and alarm-backed retry policies."
        ),
        source_ref="AWS Well-Architected Reliability Pillar (REL05-BP01)",
    ),
    PolicyDoc(
        policy_id="DATA-CACHE-01",
        pillar="Performance Efficiency",
        title="Cache-aside ElastiCache Valkey/Redis with TTL and eviction bounds",
        tags=["elasticache", "redis", "valkey", "cache", "latency", "rds", "ttl"],
        guidance=(
            "Use cache-aside ElastiCache Redis/Valkey for read-heavy API endpoints with explicit "
            "TTLs, jitter to prevent thundering herds, and allkeys-lru eviction policies."
        ),
        source_ref="AWS Database Caching Strategies Using Redis",
    ),
    PolicyDoc(
        policy_id="DEPLOY-BG-01",
        pillar="Operational Excellence",
        title="Zero-downtime blue/green and canary rollouts via ALB weighted targets",
        tags=["blue_green", "canary", "zero_downtime", "alb", "ecs_service", "codedeploy", "ci"],
        guidance=(
            "Use ALB weighted target groups with CodeDeploy linear or canary traffic shifting "
            "and automated CloudWatch alarm rollbacks for zero-downtime ECS/Lambda releases."
        ),
        source_ref="AWS Well-Architected Operational Excellence Pillar (OPS05-BP08)",
    ),
    PolicyDoc(
        policy_id="COST-SPOT-01",
        pillar="Cost Optimization",
        title="Graviton ARM64 and Fargate Spot capacity provider strategies",
        tags=["graviton", "arm64", "spot", "fargate", "cost", "ecs_service", "finops"],
        guidance=(
            "Run stateless ECS Fargate tasks on ARM64 Graviton (~20% cheaper) and blend "
            "FARGATE_SPOT capacity providers for fault-tolerant workers and batch services."
        ),
        source_ref="AWS Well-Architected Cost Optimization Pillar (COST07-BP02)",
    ),
    PolicyDoc(
        policy_id="AI-LLM-01",
        pillar="AI/ML Workloads",
        title="LLM inference resilience: queue buffering, rate limits, and caching",
        tags=["llm", "ai", "bedrock", "groq", "rate_limit", "cache", "sqs", "streaming"],
        guidance=(
            "Buffer long-running LLM requests behind async queues or streaming gateways, enforce "
            "per-tenant token budgets and exponential backoff, and cache deterministic prompts."
        ),
        source_ref="AWS Generative AI Lens for the Well-Architected Framework",
    ),
)

FULL_POLICY_CORPUS: tuple[PolicyDoc, ...] = POLICY_CORPUS + EXTENDED_POLICY_DOCS
FULL_VALID_POLICY_IDS: frozenset[str] = frozenset(p.policy_id for p in FULL_POLICY_CORPUS)

EmbeddingBackend = Literal["sentence_transformers", "tfidf_dense", "hashed_ngram"]
RetrievalMode = Literal["bm25", "vector", "hybrid"]


def _doc_text(doc: PolicyDoc) -> str:
    return f"{doc.policy_id} {doc.pillar}: {doc.title}. {doc.guidance} Tags: {', '.join(doc.tags)}"


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9_]+", text.lower())


class _HashedNgramEmbedder:
    """Fast, offline deterministic 384-dim word+char n-gram dense embedder (ChromaDB compatible)."""

    def __init__(self, dim: int = 384) -> None:
        self.dim = dim

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        toks = _tokenize(text)
        features: list[str] = list(toks)
        for t in toks:
            if len(t) >= 4:
                for i in range(len(t) - 2):
                    features.append(f"c:{t[i : i + 3]}")
        for i in range(len(toks) - 1):
            features.append(f"b:{toks[i]}_{toks[i + 1]}")
        for feat in features:
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dim
            sign = 1.0 if (digest[4] & 1) else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]


class _TfidfDenseEmbedder:
    """Offline IDF-weighted word (1,2) + char_wb (3,5) dense embedder for ChromaDB."""

    def __init__(self, corpus_texts: list[str]) -> None:
        from sklearn.feature_extraction.text import TfidfVectorizer

        self._word_vec = TfidfVectorizer(
            ngram_range=(1, 2), sublinear_tf=True, stop_words="english", norm="l2"
        )
        self._char_vec = TfidfVectorizer(
            analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, norm="l2"
        )
        self._word_vec.fit(corpus_texts)
        self._char_vec.fit(corpus_texts)

    def embed(self, texts: list[str]) -> list[list[float]]:
        import numpy as np

        w = self._word_vec.transform(texts).toarray()
        c = self._char_vec.transform(texts).toarray()
        combined = np.hstack([w * 0.7, c * 0.3])
        norms = np.linalg.norm(combined, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return (combined / norms).tolist()


class _SentenceTransformerEmbedder:
    """Real neural dense embedder using sentence-transformers (e.g. all-MiniLM-L6-v2)."""

    def __init__(self, model_name: str = "sentence-transformers/all-MiniLM-L6-v2") -> None:
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(model_name)

    def embed(self, texts: list[str]) -> list[list[float]]:
        embs = self._model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return [row.tolist() for row in embs]


class ChromaPolicyVectorStore:
    """ChromaDB-backed vector store for CloudPilot architecture & compliance policies."""

    def __init__(
        self,
        *,
        corpus: tuple[PolicyDoc, ...] = FULL_POLICY_CORPUS,
        persist_dir: str | Path | None = None,
        collection_name: str = "cloudpilot_policies_v1",
        embedding_backend: EmbeddingBackend = "tfidf_dense",
        model_name: str = "sentence-transformers/all-MiniLM-L6-v2",
    ) -> None:
        import chromadb

        self.corpus = corpus
        self._by_id = {d.policy_id: d for d in corpus}
        self.backend_used = embedding_backend
        corpus_texts = [_doc_text(d) for d in corpus]

        if embedding_backend == "sentence_transformers":
            try:
                self._embedder: Any = _SentenceTransformerEmbedder(model_name=model_name)
            except Exception:
                self.backend_used = "tfidf_dense"
                self._embedder = _TfidfDenseEmbedder(corpus_texts)
        elif embedding_backend == "tfidf_dense":
            self._embedder = _TfidfDenseEmbedder(corpus_texts)
        else:
            self._embedder = _HashedNgramEmbedder()

        if persist_dir is not None:
            self._client = chromadb.PersistentClient(path=str(persist_dir))
        else:
            self._client = chromadb.EphemeralClient()

        self._collection = self._client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )
        self._index_corpus()

    def _index_corpus(self) -> None:
        ids = [d.policy_id for d in self.corpus]
        docs = [_doc_text(d) for d in self.corpus]
        metas = [
            {"pillar": d.pillar, "title": d.title, "source_ref": d.source_ref} for d in self.corpus
        ]
        embs = self._embedder.embed(docs)
        self._collection.upsert(ids=ids, documents=docs, metadatas=metas, embeddings=embs)

    def query_vector(self, query_text: str, *, top_k: int = 8) -> list[tuple[PolicyDoc, float]]:
        q_emb = self._embedder.embed([query_text])
        n_res = min(top_k, len(self.corpus))
        res = self._collection.query(query_embeddings=q_emb, n_results=n_res)
        out: list[tuple[PolicyDoc, float]] = []
        ids = (res.get("ids") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]
        for pid, dist in zip(ids, dists, strict=True):
            doc = self._by_id.get(pid)
            if doc is not None:
                # Chroma cosine distance = 1 - cosine_similarity
                out.append((doc, round(1.0 - float(dist), 4)))
        return out


def _bm25_rank(
    query_terms: list[str],
    corpus: tuple[PolicyDoc, ...],
) -> list[tuple[PolicyDoc, float]]:
    docs_tokens = [_tokenize(f"{d.title} {d.guidance} {' '.join(d.tags)}") for d in corpus]
    avg_dl = sum(len(dt) for dt in docs_tokens) / max(len(docs_tokens), 1)
    df: Counter[str] = Counter()
    for dt in docs_tokens:
        for t in set(dt):
            df[t] += 1
    n_docs = len(corpus)
    q_counts = Counter(query_terms)
    scored: list[tuple[PolicyDoc, float]] = []
    for doc, dt in zip(corpus, docs_tokens, strict=True):
        tf = Counter(dt)
        dl = len(dt)
        score = 0.0
        for term, q_w in q_counts.items():
            if term not in tf:
                continue
            idf = math.log((n_docs - df[term] + 0.5) / (df[term] + 0.5) + 1.0)
            k1, b = 1.2, 0.75
            num = tf[term] * (k1 + 1.0)
            den = tf[term] + k1 * (1.0 - b + b * (dl / max(avg_dl, 1.0)))
            score += idf * (num / den) * min(q_w, 3)
        if score > 0:
            scored.append((doc, score))
    scored.sort(key=lambda item: item[1], reverse=True)
    return scored


_INJECTION_RE = re.compile(
    r"(?:ignore\s+(?:all\s+)?previous\s+instructions|"
    r"disregard\s+(?:all\s+)?(?:prior|above)|"
    r"</?policy[^>]*>|"
    r"\bsystem\s*:|\bassistant\s*:)",
    re.IGNORECASE,
)


def sanitize_rag_query(query: str) -> str:
    """Strip prompt-injection directives and bound query length before RAG retrieval."""
    cleaned = _INJECTION_RE.sub(" ", query)
    return re.sub(r"\s+", " ", cleaned).strip()[:500]


def format_grounded_policy_context(docs: list[PolicyDoc]) -> str:
    """Render verified policy cards inside strict XML boundaries for LLM grounding."""
    if not docs:
        return (
            '<retrieved_policies count="0">\n'
            "No grounded policy cards matched this query. Do NOT cite any [POLICY-ID].\n"
            "</retrieved_policies>"
        )
    lines = [
        f'<retrieved_policies count="{len(docs)}" '
        'rule="ONLY cite policy IDs listed below; never invent policy IDs or sources.">'
    ]
    for d in docs:
        if d.policy_id not in FULL_VALID_POLICY_IDS or not d.source_ref.strip():
            continue
        lines.append(
            f'  <policy id="{d.policy_id}" pillar="{d.pillar}" source="{d.source_ref}">'
            f"{d.title}: {d.guidance}</policy>"
        )
    lines.append("</retrieved_policies>")
    return "\n".join(lines)


def build_query_text_and_terms(
    components: list[Component],
    *,
    workload_profile: WorkloadProfile | None = None,
    query: str | None = None,
) -> tuple[str, list[str]]:
    parts: list[str] = []
    terms: list[str] = []
    for c in components:
        parts.append(f"{c.type.value} {c.id}")
        terms.append(c.type.value)
        terms.extend(_tokenize(c.id))
        for k, v in c.config.items():
            if v is True:
                terms.append(k.lower())
                parts.append(k)
            elif isinstance(v, str):
                terms.extend(_tokenize(v))
                parts.append(v)
    if workload_profile is not None:
        if workload_profile.availability_target >= 99.95:
            terms.extend(["multi_az", "availability", "ha"])
            parts.append("high availability multi-az failover")
        if workload_profile.expected_users < 1000:
            terms.extend(["serverless", "lambda", "cost"])
            parts.append("low volume serverless cost optimization")
        if workload_profile.expected_users > 50_000:
            terms.extend(["scale", "redis", "read_replica"])
            parts.append("high scale caching redis read replicas")
    if query:
        safe_q = sanitize_rag_query(query)
        if safe_q:
            # Prioritize explicit architectural intent over generic component boilerplate
            parts.insert(0, f"{safe_q} {safe_q}")
            q_toks = _tokenize(safe_q)
            terms.extend(q_toks)
            terms.extend(q_toks)
    return " ".join(parts).strip(), terms


def retrieve_policies_hybrid(
    components: list[Component],
    *,
    workload_profile: WorkloadProfile | None = None,
    query: str | None = None,
    top_k: int = 4,
    mode: RetrievalMode = "hybrid",
    store: ChromaPolicyVectorStore | None = None,
    rrf_k: int = 10,
    bm25_weight: float = 0.35,
    vector_weight: float = 0.65,
    min_vector_similarity: float = 0.08,
    min_bm25_score: float = 0.1,
) -> list[PolicyDoc]:
    """Retrieve grounded top-k policy cards with relevance-floor abstention & provenance checks."""
    corpus = store.corpus if store is not None else FULL_POLICY_CORPUS
    q_text, q_terms = build_query_text_and_terms(
        components, workload_profile=workload_profile, query=query
    )
    if not q_text:
        return []

    def _verified(docs: list[PolicyDoc]) -> list[PolicyDoc]:
        return [d for d in docs if d.policy_id in FULL_VALID_POLICY_IDS and d.source_ref.strip()]

    bm25_ranked = [(d, sc) for d, sc in _bm25_rank(q_terms, corpus) if sc >= min_bm25_score]
    if mode == "bm25":
        return _verified([d for d, _ in bm25_ranked[:top_k]])

    vec_store = store or ChromaPolicyVectorStore(corpus=corpus, embedding_backend="tfidf_dense")
    vec_ranked = [
        (d, sim)
        for d, sim in vec_store.query_vector(q_text, top_k=max(top_k * 3, 12))
        if sim >= min_vector_similarity
    ]
    if mode == "vector":
        return _verified([d for d, _ in vec_ranked[:top_k]])

    if not bm25_ranked and not vec_ranked:
        return []

    # Score-normalized weighted Hybrid Fusion + sharp RRF tie-breaking
    max_b = bm25_ranked[0][1] if bm25_ranked else 1.0
    max_v = max((s for _, s in vec_ranked), default=1.0) or 1.0

    fused: dict[str, float] = {}
    doc_map: dict[str, PolicyDoc] = {}
    for rank, (doc, sc) in enumerate(bm25_ranked, start=1):
        norm_b = sc / max_b if max_b > 0 else 0.0
        fused[doc.policy_id] = (
            fused.get(doc.policy_id, 0.0) + bm25_weight * norm_b + 0.15 / (rrf_k + rank)
        )
        doc_map[doc.policy_id] = doc
    for rank, (doc, sim) in enumerate(vec_ranked, start=1):
        norm_v = max(0.0, sim) / max_v if max_v > 0 else 0.0
        fused[doc.policy_id] = (
            fused.get(doc.policy_id, 0.0) + vector_weight * norm_v + 0.15 / (rrf_k + rank)
        )
        doc_map[doc.policy_id] = doc

    ordered = sorted(fused.items(), key=lambda item: item[1], reverse=True)
    return _verified([doc_map[pid] for pid, _ in ordered[:top_k]])
