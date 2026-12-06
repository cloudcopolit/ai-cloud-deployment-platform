"""Stage M2 tests: multi-artifact parsers, tool adapters, and port-hijack/Dockerfile fixes."""

from __future__ import annotations

import uuid

import pytest
from cloudpilot_ai.analysis.agent import analyze_repository_with_trace
from cloudpilot_ai.contracts import AnalysisRequest, RepositoryRef
from cloudpilot_ai.errors import Budget
from cloudpilot_ai.parsers import (
    parse_cdk_or_pulumi,
    parse_cloudformation_file,
    parse_code_endpoints,
    parse_compose_file,
    parse_dockerfile,
    parse_helm_chart,
    parse_kubernetes_manifests,
    parse_openapi_endpoints,
    parse_proto_endpoints,
    parse_terraform_file,
    run_controlled_tool,
)
from cloudpilot_ai.trace import Tracer

from tests.fakes import SHA, MemoryRepo, RecordingSink


def test_redis_client_port_does_not_hijack_fastapi_http_port() -> None:
    repo = MemoryRepo(
        {
            "requirements.txt": "fastapi==0.115.0\nredis==5.0.0\n",
            "main.py": (
                "from fastapi import FastAPI\n"
                "import redis\n"
                "app = FastAPI()\n"
                'r = redis.Redis(host="localhost", port=6379)\n'
            ),
        }
    )
    req = AnalysisRequest(
        job_id=uuid.UUID(int=20),
        correlation_id="m2-port",
        repository=RepositoryRef(owner="acme", name="api", branch="main", commit_sha=SHA),
        github_installation_ref="ref",
    )
    sink = RecordingSink()
    with Tracer(sink).run("ANALYSIS", {}) as run:
        out = analyze_repository_with_trace(
            req, repository=repo, llm=None, run=run, budget=Budget(seconds=20)
        )
    assert out.report.services[0].port == 8000


def test_multistage_dockerfile_uses_final_stage_expose_and_ignores_comments() -> None:
    df = (
        "# We do not expose debug port in prod\n"
        "FROM python:3.12 AS dev\n"
        "EXPOSE 9229\n"
        "FROM python:3.12-slim AS prod\n"
        "USER appuser\n"
        "EXPOSE 8000\n"
        'CMD ["uvicorn", "main:app"]\n'
    )
    repo = MemoryRepo({"Dockerfile": df})
    req = AnalysisRequest(
        job_id=uuid.UUID(int=21),
        correlation_id="m2-df",
        repository=RepositoryRef(owner="acme", name="api", branch="main", commit_sha=SHA),
        github_installation_ref="ref",
    )
    sink = RecordingSink()
    with Tracer(sink).run("ANALYSIS", {}) as run:
        out = analyze_repository_with_trace(
            req, repository=repo, llm=None, run=run, budget=Budget(seconds=20)
        )
    svc = out.report.services[0]
    assert svc.port == 8000
    expose_ev = [e for e in svc.evidence if e.detector == "dockerfile_expose"]
    assert expose_ev
    assert expose_ev[0].line_start == 6

    parsed = parse_dockerfile("Dockerfile", df)
    assert parsed.final_user == "appuser"
    assert parsed.expose_ports == [8000]
    assert len(parsed.stages) == 2


def test_compose_k8s_and_helm_parsers() -> None:
    compose = parse_compose_file(
        "docker-compose.yml",
        (
            "services:\n"
            "  api:\n"
            "    build: ./api\n"
            '    ports: ["127.0.0.1:8080:8000"]\n'
            "    depends_on: [db]\n"
            "  db:\n"
            "    image: postgres:16\n"
        ),
    )
    assert compose["api"].ports[0].host_port == 8080
    assert compose["api"].ports[0].container_port == 8000
    assert compose["api"].depends_on == ["db"]

    k8s = parse_kubernetes_manifests(
        "k8s/app.yaml",
        (
            "apiVersion: apps/v1\n"
            "kind: Deployment\n"
            "metadata:\n  name: api\n"
            "spec:\n  replicas: 2\n"
            "---\n"
            "apiVersion: v1\n"
            "kind: Secret\n"
            "metadata:\n  name: db-secret\n"
            "stringData:\n  DB_PASSWORD: TopSecretNeverLeak\n"
        ),
    )
    assert len(k8s) == 2
    secret_res = k8s[1]
    assert secret_res.attributes["data_keys"] == ["DB_PASSWORD"]
    assert "TopSecretNeverLeak" not in str(secret_res.attributes)

    helm = parse_helm_chart("charts/api/Chart.yaml", "name: api\nversion: 0.1.0\n")
    assert helm
    assert helm[0].resource_type == "HelmChart"


def test_terraform_cloudformation_cdk_and_api_parsers() -> None:
    tf_text = """
# Security group comment
resource "aws_security_group" "alb" {
  vpc_id = aws_vpc.main.id
  ingress {
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_iam_role_policy" "bad" {
  policy = jsonencode({
    Statement = [{
      Action   = "*"
      Resource = "*"
    }]
  })
}
"""
    tf = parse_terraform_file("infra/main.tf", tf_text)
    assert len(tf) == 2
    assert tf[0].id == "tf:aws_security_group.alb"
    assert "aws_vpc.main.id" in tf[0].references
    assert tf[0].attributes["ingress"][0]["cidr_blocks"] == ["0.0.0.0/0"]
    assert tf[1].attributes["policy"]["Statement"][0]["Action"] == "*"

    cfn_text = """
AWSTemplateFormatVersion: '2010-09-09'
Resources:
  AppBucket:
    Type: AWS::S3::Bucket
  AppRole:
    Type: AWS::IAM::Role
    DependsOn: AppBucket
    Properties:
      RoleName: !Sub "${AWS::StackName}-role"
      BucketRef: !Ref AppBucket
"""
    cfn = parse_cloudformation_file("template.yaml", cfn_text)
    assert len(cfn) == 2
    assert "AppBucket" in cfn[1].references
    assert cfn[1].depends_on == ["AppBucket"]

    cdk = parse_cdk_or_pulumi("cdk.json", '{"app": "npx ts-node bin/app.ts"}')
    assert cdk
    assert cdk[0].resource_type == "CDKApp"

    oa = parse_openapi_endpoints(
        "api", "openapi.yaml", "openapi: 3.0.0\npaths:\n  /health:\n    get: {}\n"
    )
    assert oa
    assert oa[0].path == "/health"

    grpc = parse_proto_endpoints(
        "grpc", "svc.proto", "service Greeter {\n  rpc SayHello (A) returns (B);\n}\n"
    )
    assert grpc
    assert grpc[0].path == "/Greeter/SayHello"

    routes = parse_code_endpoints("api", "main.py", '@app.get("/items")\ndef items(): pass\n')
    assert routes
    assert routes[0].method == "GET"
    assert routes[0].path == "/items"


def test_controlled_tool_adapter_allowlist_and_unavailable() -> None:
    with pytest.raises(ValueError, match="allowlist"):
        run_controlled_tool("bash", {"a.txt": "echo hi"})
    rec = run_controlled_tool(
        "cfn-lint", {"template.yaml": "AWSTemplateFormatVersion: '2010-09-09'\n"}
    )
    assert rec.tool_name == "cfn-lint"
    assert rec.validation_status in {"unavailable", "validated", "failed"}


def test_terraform_static_for_each_and_count_expansion() -> None:
    tf_text = """
resource "aws_subnet" "pub" {
  for_each = toset(["us-east-1a", "us-east-1b"])
  availability_zone = each.key
}

resource "aws_nat_gateway" "gw" {
  count = 2
}
"""
    res = parse_terraform_file("net.tf", tf_text)
    assert len(res) == 2
    assert res[0].attributes.get("_for_each_keys") == ["us-east-1a", "us-east-1b"]
    assert res[1].attributes.get("_count") == 2
