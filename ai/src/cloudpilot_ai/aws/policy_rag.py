"""Lightweight deterministic Policy, Framework, Serverless & Terraform Docs RAG retriever."""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Literal

from pydantic import Field

from cloudpilot_ai.aws.doc_ingestor import ChunkProvenance
from cloudpilot_ai.contracts import Component, Strict, WorkloadProfile


class PolicyDoc(Strict):
    """A grounded AWS Well-Architected, Framework, Serverless, or Terraform policy card."""

    policy_id: str
    pillar: str
    title: str
    tags: list[str] = Field(default_factory=list)
    guidance: str
    source_ref: str
    provenance: ChunkProvenance | None = None


POLICY_CORPUS: tuple[PolicyDoc, ...] = (
    PolicyDoc(
        policy_id="WAF-SEC-01",
        pillar="Security",
        title="Least-privilege security groups & private data subnets",
        tags=["vpc", "alb", "ecs_service", "rds", "elasticache", "security"],
        guidance=(
            "Place RDS and ElastiCache in private subnets and restrict service ingress solely "
            "to the ALB security group rather than 0.0.0.0/0."
        ),
        source_ref="AWS Well-Architected Security Pillar (SEC05-BP02)",
    ),
    PolicyDoc(
        policy_id="WAF-SEC-02",
        pillar="Security",
        title="Runtime secrets via AWS Secrets Manager",
        tags=["secrets_manager", "ecs_service", "lambda", "rds", "secrets"],
        guidance=(
            "Never hardcode credentials in IaC, Ansible, or container images; inject DB passwords "
            "and API keys at runtime from Secrets Manager with KMS encryption."
        ),
        source_ref="AWS Well-Architected Security Pillar (SEC02-BP03)",
    ),
    PolicyDoc(
        policy_id="WAF-SEC-03",
        pillar="Security",
        title="Private S3 origin with CloudFront OAC",
        tags=["s3", "cloudfront", "static_site", "oac"],
        guidance=(
            "Block all S3 public access and serve static assets exclusively through CloudFront "
            "Origin Access Control (OAC) over HTTPS."
        ),
        source_ref="AWS Well-Architected Security Pillar (SEC06-BP01)",
    ),
    PolicyDoc(
        policy_id="WAF-REL-01",
        pillar="Reliability",
        title="Multi-AZ database deployment for >=99.95% SLA",
        tags=["rds", "multi_az", "availability", "99.99", "ha"],
        guidance=(
            "Enable Multi-AZ for RDS when availability targets >= 99.95% to provide automatic "
            "synchronous failover across Availability Zones."
        ),
        source_ref="AWS Well-Architected Reliability Pillar (REL10-BP01)",
    ),
    PolicyDoc(
        policy_id="WAF-COST-01",
        pillar="Cost Optimization",
        title="Serverless-first for low-volume (<1K users) workloads",
        tags=["lambda", "dynamodb", "serverless", "aurora", "cost", "fargate", "apprunner"],
        guidance=(
            "Prefer pay-per-request Lambda + DynamoDB or Aurora Serverless v2 for spiky or "
            "<1K user workloads to avoid idle 24/7 compute charges."
        ),
        source_ref="AWS Well-Architected Cost Optimization Pillar (COST06-BP02)",
    ),
    PolicyDoc(
        policy_id="WAF-PERF-01",
        pillar="Performance Efficiency",
        title="In-memory caching & read replicas above 50K users",
        tags=["elasticache", "redis", "rds", "read_replica", "scale"],
        guidance=(
            "Pair RDS with ElastiCache Redis and read replicas when expected users exceed 50K "
            "or peak-to-average ratio is high."
        ),
        source_ref="AWS Well-Architected Performance Pillar (PERF03-BP04)",
    ),
    PolicyDoc(
        policy_id="WAF-OPS-01",
        pillar="Operational Excellence",
        title="Centralized structured logging with retention bounds",
        tags=["cloudwatch", "ecs_service", "lambda", "logs"],
        guidance=(
            "Stream container and Lambda stdout/stderr to CloudWatch Logs with explicit "
            "retention policies (7-30 days) to control log storage cost."
        ),
        source_ref="AWS Well-Architected Operational Excellence Pillar (OPS04-BP02)",
    ),
    PolicyDoc(
        policy_id="TF-MOD-01",
        pillar="Terraform Best Practices",
        title="Parameterized Terraform modules with remote state & encryption",
        tags=["terraform", "hcl", "vpc", "rds", "ecs_service"],
        guidance=(
            "Parameterize region, instance_class, and capacity bounds via variables, enable "
            "storage_encrypted=true on RDS, and avoid hardcoded secrets in .tf files."
        ),
        source_ref="HashiCorp AWS Terraform Best Practices",
    ),
    PolicyDoc(
        policy_id="FW-PY-01",
        pillar="Framework Deployment",
        title="FastAPI / Django ASGI-WSGI worker sizing on ECS & Lambda",
        tags=["python", "fastapi", "django", "flask", "uvicorn", "gunicorn", "ecs_service"],
        guidance=(
            "Run FastAPI with Uvicorn/Gunicorn behind ALB health checks (/health) on ECS Fargate "
            "for persistent DB pools, or Mangum on AWS Lambda for bursty <1K user APIs."
        ),
        source_ref="AWS Containers & Python Framework Deployment Guide",
    ),
    PolicyDoc(
        policy_id="FW-JS-01",
        pillar="Framework Deployment",
        title="Node.js / Next.js / NestJS container & edge split",
        tags=["node", "nodejs", "nextjs", "nestjs", "express", "cloudfront", "s3"],
        guidance=(
            "Serve static Next.js/React assets via S3 + CloudFront OAC, and run stateful "
            "NestJS/Express APIs on ECS Fargate or App Runner with graceful SIGTERM handling."
        ),
        source_ref="AWS Amplify & ECS Node.js Deployment Best Practices",
    ),
    PolicyDoc(
        policy_id="FW-JVM-01",
        pillar="Framework Deployment",
        title="Spring Boot / Go container memory & cold-start guidance",
        tags=["java", "spring", "go", "gin", "ecs_service", "fargate"],
        guidance=(
            "Avoid cold-start penalties for JVM/Spring Boot APIs by preferring ECS Fargate or "
            "App Runner over Lambda unless SnapStart is explicitly configured."
        ),
        source_ref="AWS Java & Go Microservices Deployment Guide",
    ),
    PolicyDoc(
        policy_id="SLS-CMP-01",
        pillar="Serverless Selection",
        title="Lambda vs. ECS Fargate vs. App Runner decision matrix",
        tags=["lambda", "fargate", "apprunner", "serverless", "ecs_service"],
        guidance=(
            "Choose AWS Lambda for event-driven/low-RPS (<1K users) APIs, AWS App Runner for "
            "simple stateless HTTP containers, and ECS Fargate for multi-service VPC/RDS stacks."
        ),
        source_ref="AWS Serverless vs. Containers Decision Guide",
    ),
    PolicyDoc(
        policy_id="ANS-OPS-01",
        pillar="Configuration Management",
        title="Idempotent Ansible host hardening for EC2 targets",
        tags=["ansible", "ec2", "other", "docker", "systemd", "firewall"],
        guidance=(
            "When deploying to EC2 VMs, use idempotent Ansible playbooks with UFW least-privilege "
            "ports, Docker daemon setup, and non-root systemd service units."
        ),
        source_ref="Ansible AWS EC2 & CIS Hardening Guidelines",
    ),
)

VALID_POLICY_IDS: frozenset[str] = frozenset(p.policy_id for p in POLICY_CORPUS)


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9_]+", text.lower())


def retrieve_policies(
    components: list[Component],
    *,
    workload_profile: WorkloadProfile | None = None,
    query: str | None = None,
    top_k: int = 4,
    mode: Literal["bm25", "vector", "hybrid"] = "bm25",
    store: Any = None,
) -> list[PolicyDoc]:
    """Retrieve the top-k relevant AWS WAF, Framework, Serverless, and Terraform policy cards."""
    if mode in {"vector", "hybrid"}:
        from cloudpilot_ai.aws.vector_rag import retrieve_policies_hybrid

        return retrieve_policies_hybrid(
            components,
            workload_profile=workload_profile,
            query=query,
            top_k=top_k,
            mode=mode,
            store=store,
        )
    query_terms: list[str] = [c.type.value for c in components]
    for c in components:
        query_terms.extend(_tokens(c.id))
        for k, v in c.config.items():
            if v is True:
                query_terms.append(k.lower())
            elif isinstance(v, str):
                query_terms.extend(_tokens(v))
    if workload_profile is not None:
        if workload_profile.availability_target >= 99.95:
            query_terms.extend(["multi_az", "availability", "ha"])
        if workload_profile.expected_users < 1000:
            query_terms.extend(["serverless", "lambda", "cost"])
        if workload_profile.expected_users > 50_000:
            query_terms.extend(["scale", "redis", "read_replica"])
    if query:
        query_terms.extend(_tokens(query))

    docs_tokens = [_tokens(f"{d.title} {d.guidance} {' '.join(d.tags)}") for d in POLICY_CORPUS]
    avg_dl = sum(len(dt) for dt in docs_tokens) / max(len(docs_tokens), 1)
    df: Counter[str] = Counter()
    for dt in docs_tokens:
        for t in set(dt):
            df[t] += 1

    n_docs = len(POLICY_CORPUS)
    scored: list[tuple[float, PolicyDoc]] = []
    q_counts = Counter(query_terms)
    for doc, dt in zip(POLICY_CORPUS, docs_tokens, strict=True):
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
            scored.append((score, doc))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [doc for _, doc in scored[:top_k]]
