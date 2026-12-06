"""Stage M5/M6 tests: provider fallback, context slicing, GroundingGate, and conditional graph."""

from __future__ import annotations

import json
import uuid

import httpx
from cloudpilot_ai.analysis.policy import PolicyParams
from cloudpilot_ai.analysis.snapshot import take_snapshot
from cloudpilot_ai.contracts import AnalysisRequest, RepositoryRef
from cloudpilot_ai.errors import AgentError, Budget, ErrorCode
from cloudpilot_ai.graphs import build_cir
from cloudpilot_ai.intelligence import ArtifactCache
from cloudpilot_ai.llm.capabilities import prompt_char_limit_for
from cloudpilot_ai.llm.context_builder import build_sliced_context
from cloudpilot_ai.llm.gateway import GatewayConfig, MultiProviderGateway
from cloudpilot_ai.llm.providers import Completion, GeminiProvider, ollama_provider
from cloudpilot_ai.models.findings import DiagnosticFinding, DiagnosticSeverity, SourceLocation
from cloudpilot_ai.ontology import EpistemicStatus
from cloudpilot_ai.pipelines.diagnostic_graph import run_comprehensive_analysis
from cloudpilot_ai.ports import LLMResponse
from cloudpilot_ai.verification import verify_and_reconcile
from pydantic import BaseModel

from tests.fakes import SHA, MemoryRepo


class _DummySchema(BaseModel):
    ok: bool


def test_gateway_falls_back_to_next_provider_on_invalid_output() -> None:
    class _BadProvider:
        name = "groq"

        def list_models(self) -> list[str]:
            return ["llama-test"]

        def choose_model(self, models: list[str], override: str | None) -> str | None:
            return "llama-test"

        def complete(
            self, model: str, *, system: str, user: str, schema: type[BaseModel]
        ) -> Completion:
            return Completion(
                text="{bad json", parsed=None, input_tokens=10, output_tokens=5, latency_ms=5
            )

    class _GoodProvider:
        name = "anthropic"

        def list_models(self) -> list[str]:
            return ["claude-sonnet"]

        def choose_model(self, models: list[str], override: str | None) -> str | None:
            return "claude-sonnet"

        def complete(
            self, model: str, *, system: str, user: str, schema: type[BaseModel]
        ) -> Completion:
            return Completion(
                text='{"ok": true}', parsed=None, input_tokens=12, output_tokens=6, latency_ms=5
            )

    gw = MultiProviderGateway(
        GatewayConfig(
            priority=["groq", "anthropic"],
            keys={"groq": "k1", "anthropic": "k2"},
            fallback_on_invalid_output=True,
        ),
        factories={"groq": lambda _k: _BadProvider(), "anthropic": lambda _k: _GoodProvider()},
    )
    resp = gw.complete_json(task="t", system="s", user="u", schema=_DummySchema)
    assert isinstance(resp.data, _DummySchema)
    assert resp.data.ok is True
    assert gw.last_provider == "anthropic"


def test_gemini_response_schema_and_ollama_and_context_slicing() -> None:
    seen_bodies: list[dict[str, object]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen_bodies.append(json.loads(req.content))
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}],
                "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 2},
            },
        )

    gem = GeminiProvider("gem-key", transport=httpx.MockTransport(handler))
    comp = gem.complete("gemini-2.5-flash", system="sys", user="hi", schema=_DummySchema)
    assert comp.text == '{"ok": true}'
    gen_cfg = seen_bodies[0]["generationConfig"]
    assert isinstance(gen_cfg, dict)
    assert "responseSchema" in gen_cfg

    ol = ollama_provider("http://localhost:11434/v1")
    assert ol.name == "ollama"
    assert prompt_char_limit_for("groq") == 12_000

    # Shared-file deduplication in context builder
    repo = MemoryRepo(
        {
            "a/Dockerfile": "FROM python:3.12\nEXPOSE 8000\n",
            "b/Dockerfile": "FROM python:3.12\nEXPOSE 8000\n",
        }
    )
    snap = take_snapshot(repo, budget=Budget(seconds=10), max_files=10, max_total_bytes=100_000)
    from cloudpilot_ai.analysis.facts import Facts

    cir = build_cir(snap, Facts(snapshot=snap, repo_name="demo"))
    ctx, shown = build_sliced_context(cir, snap, target_files=["a/Dockerfile", "b/Dockerfile"])
    assert 'identical_to="a/Dockerfile"' in ctx
    assert len(shown) == 2


def test_grounding_gate_rejects_hallucinations_and_preserves_conflicts() -> None:
    repo = MemoryRepo(
        {"infra/main.tf": 'resource "aws_vpc" "main" {\n  cidr_block = "10.0.0.0/16"\n}\n'}
    )
    snap = take_snapshot(repo, budget=Budget(seconds=10), max_files=10, max_total_bytes=100_000)
    from cloudpilot_ai.analysis.facts import Facts

    cir = build_cir(snap, Facts(snapshot=snap, repo_name="demo"))

    det = [
        DiagnosticFinding(
            finding_id="CP-AWS-NET-001-det",
            rule_id="CP-AWS-NET-001",
            title="VPC check",
            category="networking",
            severity=DiagnosticSeverity.WARNING,
            description="Deterministic observation",
            affected_components=["tf:aws_vpc.main"],
            locations=[SourceLocation(file_path="infra/main.tf", line_start=1)],
            analysis_method="deterministic_rule",
            verification_status=EpistemicStatus.FACT_DIRECT,
        )
    ]
    proposals = [
        # Hallucinated file -> rejected
        DiagnosticFinding(
            finding_id="",
            rule_id="CP-LLM-1",
            title="Fake file",
            category="architecture",
            severity=DiagnosticSeverity.WARNING,
            description="invented",
            locations=[SourceLocation(file_path="nonexistent.tf", line_start=1)],
            analysis_method="selective_llm",
            verification_status=EpistemicStatus.EVIDENCE_SUPPORTED_UNVERIFIED,
        ),
        # Valid file + line, conflicts with det -> CONFLICTING
        DiagnosticFinding(
            finding_id="",
            rule_id="CP-AWS-NET-001",
            title="VPC check",
            category="networking",
            severity=DiagnosticSeverity.WARNING,
            description="LLM disagrees on VPC",
            affected_components=["tf:aws_vpc.main"],
            locations=[SourceLocation(file_path="infra/main.tf", line_start=2)],
            analysis_method="selective_llm",
            verification_status=EpistemicStatus.EVIDENCE_SUPPORTED_UNVERIFIED,
        ),
    ]
    ver = verify_and_reconcile(det, proposals, cir=cir, snapshot=snap)
    assert len(ver.rejected) == 1
    assert ver.rejected[0].verification_status is EpistemicStatus.UNSUPPORTED
    assert ver.conflicts_detected == 1
    assert any(f.verification_status is EpistemicStatus.CONFLICTING for f in ver.verified)


def test_conditional_diagnostic_graph_handles_partial_llm_failure() -> None:
    class _FailingLLM:
        available = True

        def complete_json(self, **kwargs):  # type: ignore[no-untyped-def]
            raise AgentError.of(ErrorCode.LLM_TIMEOUT, "timed out")

    repo = MemoryRepo(
        {
            "requirements.txt": "fastapi==0.115.0\n",
            "Dockerfile": "FROM python:3.12\nEXPOSE 8000\n",
            "infra/main.tf": 'module "vpc" {\n  source = "./modules/vpc"\n}\n',
        }
    )
    req = AnalysisRequest(
        job_id=uuid.UUID(int=50),
        correlation_id="m6",
        repository=RepositoryRef(owner="acme", name="app", branch="main", commit_sha=SHA),
        github_installation_ref="ref",
    )
    cache = ArtifactCache()
    outcome = run_comprehensive_analysis(
        req, repository=repo, llm=_FailingLLM(), policy=PolicyParams(), cache=cache
    )
    assert outcome.report.services[0].port == 8000
    assert any("cross_layer_synthesizer:LLM_TIMEOUT" in e for e in outcome.partial_errors)
    assert outcome.comprehensive.findings  # deterministic findings preserved despite LLM failure!
    _ = LLMResponse
