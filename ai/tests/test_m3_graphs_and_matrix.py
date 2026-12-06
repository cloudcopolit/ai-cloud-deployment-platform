"""Stage M3 tests: CIR normalization, 6-view multi-graph builder, and communication matrix."""

from __future__ import annotations

import uuid

from cloudpilot_ai.analysis.agent import analyze_repository_with_trace
from cloudpilot_ai.contracts import AnalysisRequest, RepositoryRef
from cloudpilot_ai.errors import Budget
from cloudpilot_ai.graphs import build_cir, build_communication_matrix, build_graphs
from cloudpilot_ai.intelligence import take_scoped_snapshot
from cloudpilot_ai.ontology import EpistemicStatus, PortCategory
from cloudpilot_ai.trace import Tracer

from tests.fakes import SHA, MemoryRepo, RecordingSink


def test_cir_six_graphs_and_communication_matrix_end_to_end() -> None:
    files = {
        "requirements.txt": "fastapi==0.115.0\npsycopg==3.2.0\n",
        "main.py": (
            "from fastapi import FastAPI\napp = FastAPI()\n"
            '@app.get("/health")\ndef h(): return {"ok": True}\n'
        ),
        "Dockerfile": 'FROM python:3.12\nEXPOSE 8000\nCMD ["uvicorn", "main:app"]\n',
        "docker-compose.yml": (
            "services:\n"
            "  api:\n"
            "    build: .\n"
            '    ports: ["8080:8000"]\n'
            "    depends_on: [db]\n"
            "  db:\n"
            "    image: postgres:16\n"
        ),
        "infra/main.tf": (
            'resource "aws_vpc" "main" { cidr_block = "10.0.0.0/16" }\n'
            'resource "aws_security_group" "db" {\n'
            "  vpc_id = aws_vpc.main.id\n"
            "  ingress {\n"
            "    from_port = 5432\n"
            "    to_port = 5432\n"
            '    protocol = "tcp"\n'
            '    cidr_blocks = ["0.0.0.0/0"]\n'
            "  }\n"
            "}\n"
            'resource "aws_security_group" "broken" {\n'
            "  vpc_id = aws_vpc.missing.id\n"
            "}\n"
        ),
    }
    repo = MemoryRepo(files)
    req = AnalysisRequest(
        job_id=uuid.UUID(int=30),
        correlation_id="m3",
        repository=RepositoryRef(owner="acme", name="app", branch="main", commit_sha=SHA),
        github_installation_ref="ref",
    )
    sink = RecordingSink()
    with Tracer(sink).run("ANALYSIS", {}) as run:
        out = analyze_repository_with_trace(
            req, repository=repo, llm=None, run=run, budget=Budget(seconds=20)
        )
    snap = take_scoped_snapshot(
        repo, budget=Budget(seconds=20), max_files=100, max_total_bytes=1_000_000
    )
    cir = build_cir(snap, out.facts)
    assert len(cir.services) == 1
    assert cir.services[0].listener_port == 8000
    assert any(ep.path == "/health" for ep in cir.endpoints)

    graphs = build_graphs(cir)
    assert len(graphs.all_graphs()) == 6
    assert any("aws_vpc.missing.id" in a for a in graphs.deployment_dependency.anomalies)
    assert any(
        e.source == "tf:aws_security_group.db" and e.target == "tf:aws_vpc.main"
        for e in graphs.cloud_infrastructure.edges
    )
    assert "flowchart LR" in graphs.cloud_infrastructure.to_mermaid()

    matrix = build_communication_matrix(cir)
    categories = {b.category for b in matrix.port_bindings}
    assert PortCategory.DOCKERFILE_EXPOSE in categories
    assert PortCategory.HOST_PUBLISHED in categories
    assert PortCategory.CONTAINER_TARGET in categories
    assert any(
        e.potential_misconfiguration and "5432" in e.potential_misconfiguration
        for e in matrix.edges
    )
    assert any(
        e.validation_status is EpistemicStatus.REQUIRES_RUNTIME_VALIDATION for e in matrix.edges
    )
