"""Stage M1 tests: epistemic models, CIR, inventory, sub_path scoping, cache, and security."""

from __future__ import annotations

import uuid

from cloudpilot_ai.analysis.agent import analyze_repository_with_trace
from cloudpilot_ai.analysis.secrets import redact
from cloudpilot_ai.contracts import AnalysisRequest, RepositoryRef
from cloudpilot_ai.errors import Budget
from cloudpilot_ai.intelligence import (
    ArtifactCache,
    build_inventory,
    take_scoped_snapshot,
)
from cloudpilot_ai.models import (
    ArchitectureGraphs,
    CommunicationMatrix,
    DiagnosticFinding,
    DiagnosticSeverity,
    FunctionalRole,
    GraphEdge,
    GraphLayer,
    GraphNode,
    ParseMode,
    PortBinding,
    SourceLocation,
)
from cloudpilot_ai.ontology import EpistemicStatus, PortCategory, ProtocolKind
from cloudpilot_ai.trace import Tracer

from tests.fakes import SHA, MemoryRepo, RecordingSink


def test_hardened_redact_covers_multiline_yaml_json_export_env_uri_and_groq() -> None:
    raw = (
        "export DB_PASSWORD=SuperSecretExportPass123\n"
        "ENV API_SECRET=SuperSecretEnvPass123\n"
        "  password: IndentedYamlPassword123\n"
        '  "client_secret": "JsonSecretValue12345",\n'
        'JWT_SECRET="multi word secret value here"\n'
        "DATABASE_URL=postgresql://admin:EmbeddedUriPassword123@db.internal:5432/prod\n"
        "GROQ_API_KEY=gsk_abcdefghijklmnopqrstuvwxyz123456\n"
        "POSTGRES_USER=postgres\n"
        "API_KEY=<your-api-key>\n"
    )
    cleaned = redact(raw)
    for leak in (
        "SuperSecretExportPass123",
        "SuperSecretEnvPass123",
        "IndentedYamlPassword123",
        "JsonSecretValue12345",
        "multi word secret value here",
        "EmbeddedUriPassword123",
        "gsk_abcdefghijklmnopqrstuvwxyz123456",
    ):
        assert leak not in cleaned
    assert "POSTGRES_USER=postgres" in cleaned
    assert "API_KEY=<your-api-key>" in cleaned


def test_secrets_env_tfvars_and_dockerfile_cmd_are_detected_and_redacted() -> None:
    repo = MemoryRepo(
        {
            "requirements.txt": "fastapi==0.115.0\n",
            "secrets.env": "DB_PASSWORD=SuperSecretProdPass99!\n",
            "prod.tfvars": 'db_password = "SuperSecretTfvarsPass99!"\n',
            "Dockerfile": (
                "FROM python:3.12\n"
                "EXPOSE 8000\n"
                'CMD ["./server", "--token", "ghp_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"]\n'
            ),
        }
    )
    req = AnalysisRequest(
        job_id=uuid.UUID(int=10),
        correlation_id="m1-sec",
        repository=RepositoryRef(owner="acme", name="app", branch="main", commit_sha=SHA),
        github_installation_ref="ref",
    )
    sink = RecordingSink()
    with Tracer(sink).run("ANALYSIS", {}) as run:
        outcome = analyze_repository_with_trace(
            req, repository=repo, llm=None, run=run, budget=Budget(seconds=30)
        )
    blocker_msgs = [b.message for b in outcome.report.blockers if b.code == "SECRET_COMMITTED"]
    assert any("secrets.env" in m for m in blocker_msgs)
    assert any("prod.tfvars" in m for m in blocker_msgs)
    assert any("Dockerfile" in m for m in blocker_msgs)
    for ep in outcome.report.entry_points:
        assert "ghp_aaaa" not in (ep.command or "")
    for svc in outcome.report.services:
        assert "ghp_aaaa" not in str(svc.metadata.get("start_command") or "")


def test_scoped_snapshot_and_inventory_respect_sub_path_and_roles() -> None:
    repo = MemoryRepo(
        {
            "frontend/index.html": "<html>hi</html>",
            "backend/requirements.txt": "fastapi==0.115.0\n",
            "backend/Dockerfile": "FROM python:3.12\nEXPOSE 8000\n",
            "backend/openapi.yaml": "openapi: 3.0.3\npaths:\n  /health:\n    get: {}\n",
            "backend/infra/main.tf": 'resource "aws_s3_bucket" "b" {}\n',
            "backend/README.md": "# Backend\n",
        }
    )
    snap = take_scoped_snapshot(
        repo,
        budget=Budget(seconds=10),
        max_files=100,
        max_total_bytes=1_000_000,
        sub_path="backend",
    )
    assert "frontend/index.html" not in snap.files
    assert "backend/requirements.txt" in snap.files

    inv = build_inventory(snap, sub_path="backend")
    by_path = {e.path: e for e in inv.entries}
    assert by_path["backend/openapi.yaml"].functional_role is FunctionalRole.API_SPEC
    assert by_path["backend/infra/main.tf"].functional_role is FunctionalRole.IAC_TERRAFORM
    assert by_path["backend/README.md"].parse_mode is ParseMode.IGNORE


def test_artifact_cache_hits_on_same_sha_and_invalidates_on_version_change() -> None:
    cache = ArtifactCache()
    calls = 0

    def parse() -> dict[str, int]:
        nonlocal calls
        calls += 1
        return {"ok": 1}

    v1 = cache.get_or_parse(path="a.tf", content_sha256="abc", parser_version="1", parse_fn=parse)
    v2 = cache.get_or_parse(path="a.tf", content_sha256="abc", parser_version="1", parse_fn=parse)
    v3 = cache.get_or_parse(path="a.tf", content_sha256="abc", parser_version="2", parse_fn=parse)
    assert v1 == v2 == v3 == {"ok": 1}
    assert calls == 2
    assert cache.stats.hits == 1
    assert cache.stats.misses == 2


def test_graph_mermaid_and_epistemic_finding_models() -> None:
    graphs = ArchitectureGraphs()
    graphs.network_connectivity.nodes.extend(
        [
            GraphNode(id="alb", label="ALB", kind="alb", layer=GraphLayer.NETWORK_CONNECTIVITY),
            GraphNode(id="ecs", label="API", kind="ecs", layer=GraphLayer.NETWORK_CONNECTIVITY),
        ]
    )
    graphs.network_connectivity.edges.append(
        GraphEdge(
            source="alb",
            target="ecs",
            relationship_type="forwards_to:8000",
            evidence_source="terraform",
            evidence_location="infra/alb.tf:10",
            epistemic_status=EpistemicStatus.FACT_STATIC_INFERRED,
        )
    )
    mermaid = graphs.network_connectivity.to_mermaid()
    assert "flowchart LR" in mermaid
    assert "forwards_to:8000" in mermaid

    matrix = CommunicationMatrix(
        port_bindings=[
            PortBinding(
                component_id="api",
                port=8000,
                protocol=ProtocolKind.HTTP,
                category=PortCategory.APP_LISTENER,
                file_path="Dockerfile",
                line=2,
            )
        ]
    )
    assert matrix.port_bindings[0].port == 8000

    finding = DiagnosticFinding(
        finding_id="f1",
        rule_id="CP-XLAYER-001",
        title="Port mismatch",
        category="communication",
        severity=DiagnosticSeverity.HIGH,
        description="ALB target port 8080 differs from container port 8000",
        affected_components=["alb", "api"],
        locations=[SourceLocation(file_path="infra/alb.tf", line_start=12)],
        analysis_method="deterministic_rule",
        verification_status=EpistemicStatus.FACT_STATIC_INFERRED,
    )
    assert finding.verification_status is EpistemicStatus.FACT_STATIC_INFERRED
