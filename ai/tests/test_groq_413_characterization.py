
"""Offline characterization of the Groq HTTP 413 investigation.

These tests use no network requests or real provider credentials.

They characterize:
1. ProviderError.request_bytes equals the serialized HTTP request body.
2. Multi-service ALWAYS_LLM prompt assembly repeats the shared root Dockerfile.
3. The gateway applies its existing MAX_PROMPT_CHARS cap before calling
   the provider.

These tests do not change prompts, truncation, retries, models, or production
behavior.
"""

from __future__ import annotations

import uuid

import httpx
import pytest
from pydantic import BaseModel

from cloudpilot_ai.analysis.agent import analyze_repository_with_trace
from cloudpilot_ai.analysis.policy import PolicyMode, PolicyParams
from cloudpilot_ai.contracts import AnalysisRequest, RepositoryRef, Usage
from cloudpilot_ai.errors import AgentError, Budget, ErrorCode
from cloudpilot_ai.llm.gateway import MAX_PROMPT_CHARS
from cloudpilot_ai.llm.providers import ProviderError, groq_provider
from cloudpilot_ai.ports import LLMResponse
from cloudpilot_ai.trace import RunScope
from tests.fakes import MemoryRepo, RecordingSink

SERVICES = 12

DOCKERFILE = (
    "FROM node:20-alpine\n"
    + "RUN echo shared-root-dockerfile\n" * 60
    + "EXPOSE 3000\n"
)


class _Schema(BaseModel):
    ok: bool = True


@pytest.mark.parametrize(
    "prompt",
    [
        "plain ascii " * 500,
        "non-ascii é ✓ 日本語 " * 500,
    ],
)
def test_request_bytes_equals_actual_serialized_http_body(
    prompt: str,
) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            413,
            json={"error": {"message": "Request too large"}},
        )

    provider = groq_provider(
        "test-key",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(ProviderError) as caught:
        provider.complete(
            "m",
            system="sys",
            user=prompt,
            schema=_Schema,
        )

    assert caught.value.status_code == 413
    assert len(seen) == 1
    assert caught.value.request_bytes == len(seen[0].content)
    assert caught.value.request_bytes == int(
        seen[0].headers["content-length"]
    )


class _CapturingLLM:
    available = True

    def __init__(self) -> None:
        self.user: str | None = None

    def usage(self) -> Usage:
        return Usage()

    def complete_json(
        self,
        *,
        task: str,
        system: str,
        user: str,
        schema: type[BaseModel],
    ) -> LLMResponse:
        self.user = user
        raise AgentError.of(
            ErrorCode.LLM_UNAVAILABLE,
            "captured",
        )


def _multi_service_repo() -> MemoryRepo:
    files = {"Dockerfile": DOCKERFILE}
    compose = ["services:"]

    for i in range(SERVICES):
        base = f"services/svc{i:02d}"

        files[f"{base}/package.json"] = (
            '{"name": "svc%d", "scripts": {"start": "node dist/main.js"}, '
            '"dependencies": {"@nestjs/core": "^10.4.4", '
            '"@nestjs/common": "^10.4.4"}}' % i
        )

        files[f"{base}/src/main.ts"] = (
            "const app = createApp();\n"
            + "// body\n" * 200
        )

        files[f"{base}/.env.example"] = (
            "PORT=300%d\n" % (i % 10)
        )

        compose += [
            f"  svc{i:02d}:",
            "    build:",
            "      context: .",
            "      args:",
            f"        SERVICE_NAME: svc{i:02d}",
        ]

    files["docker-compose.yml"] = "\n".join(compose) + "\n"

    return MemoryRepo(files)


def _analysis_request() -> AnalysisRequest:
    return AnalysisRequest(
        job_id=uuid.uuid4(),
        correlation_id="c",
        repository=RepositoryRef(
            owner="b",
            name="multi",
            branch="b",
            commit_sha="0" * 40,
        ),
        github_installation_ref="b",
    )


def test_multi_service_always_llm_prompt_repeats_root_dockerfile_and_exceeds_gateway_cap() -> None:
    llm = _CapturingLLM()

    outcome = analyze_repository_with_trace(
        _analysis_request(),
        repository=_multi_service_repo(),
        llm=llm,
        run=RunScope(RecordingSink(), "r"),
        budget=Budget(seconds=60),
        policy=PolicyParams(
            mode=PolicyMode.ALWAYS_LLM,
            require_evidence_files=False,
        ),
    )

    assert outcome.resolution is not None
    assert llm.user is not None

    asked = llm.user.count("## Service at path")

    if asked < 2:
        pytest.fail(
            f"fixture produced {asked} service block(s); need several"
        )

    assert llm.user.count(
        '<repository_file path="Dockerfile">'
    ) == asked

    assert len(llm.user) > MAX_PROMPT_CHARS


class _CapturingProvider:
    name = "groq"

    def __init__(self) -> None:
        self.user: str | None = None

    def list_models(self) -> list[str]:
        return ["test-model"]

    def choose_model(
        self,
        models: list[str],
        override: str | None,
    ) -> str | None:
        return models[0] if models else None

    def complete(
        self,
        model: str,
        *,
        system: str,
        user: str,
        schema: type[BaseModel],
    ):
        self.user = user
        raise ProviderError(
            "invalid_request",
            "captured without network",
            status_code=413,
            request_bytes=len(user.encode("utf-8")),
        )


def test_gateway_caps_prompt_before_calling_provider() -> None:
    from cloudpilot_ai.llm import GatewayConfig, MultiProviderGateway

    provider = _CapturingProvider()

    gateway = MultiProviderGateway(
        GatewayConfig(
            priority=["groq"],
            keys={"groq": "test-key"},
        ),
        factories={"groq": lambda key: provider},
    )

    oversized_prompt = "x" * (MAX_PROMPT_CHARS + 1000)

    with pytest.raises(AgentError):
        gateway.complete_json(
            task="service_type",
            system="system",
            user=oversized_prompt,
            schema=_Schema,
        )

    assert provider.user is not None
    assert len(provider.user) == MAX_PROMPT_CHARS
