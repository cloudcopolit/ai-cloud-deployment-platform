"""Stage M4 tests: AWS capability registry, AWS/cross-layer rules, and architect/assemble fixes."""

from __future__ import annotations

import uuid

from cloudpilot_ai.analysis.agent import analyze_repository_with_trace
from cloudpilot_ai.analysis.policy import PolicyParams
from cloudpilot_ai.architecture import design_architecture
from cloudpilot_ai.aws import default_aws_registry
from cloudpilot_ai.contracts import AnalysisRequest, RepositoryRef
from cloudpilot_ai.errors import Budget
from cloudpilot_ai.intelligence import take_scoped_snapshot
from cloudpilot_ai.ontology import EpistemicStatus
from cloudpilot_ai.rules import run_deterministic_engine
from cloudpilot_ai.trace import Tracer

from tests.fakes import SHA, MemoryRepo, RecordingSink


def _run_analysis(
    files: dict[str, str], *, name: str = "shop", answers: dict[str, str] | None = None
):
    repo = MemoryRepo(files)
    req = AnalysisRequest(
        job_id=uuid.UUID(int=40),
        correlation_id="m4",
        repository=RepositoryRef(owner="acme", name=name, branch="main", commit_sha=SHA),
        github_installation_ref="ref",
        user_answers=answers or {},
    )
    sink = RecordingSink()
    with Tracer(sink).run("ANALYSIS", {}) as run:
        out = analyze_repository_with_trace(
            req,
            repository=repo,
            llm=None,
            run=run,
            budget=Budget(seconds=20),
            policy=PolicyParams(),
        )
    snap = take_scoped_snapshot(
        repo, budget=Budget(seconds=20), max_files=100, max_total_bytes=1_000_000
    )
    bundle = run_deterministic_engine(snap, out.facts)
    return out, bundle


def test_reserved_service_names_no_longer_crash_design_architecture() -> None:
    for bad_name in ("db", "logs", "secrets", "alb", "vpc"):
        out, _ = _run_analysis(
            {
                "requirements.txt": "fastapi==0.115.0\npsycopg==3.2.0\n",
                "Dockerfile": 'FROM python:3.12\nEXPOSE 8000\nCMD ["uvicorn", "main:app"]\n',
            },
            name=bad_name,
        )
        plan = design_architecture(out.report, source_analysis_id=uuid.UUID(int=1))
        assert plan.automated is True


def test_sqlite_postgresql_answer_enables_automated_rds_plan() -> None:
    out, _ = _run_analysis(
        {
            "requirements.txt": "fastapi==0.115.0\n",
            "main.py": 'import sqlite3\nconn = sqlite3.connect("app.db")\n',
            "Dockerfile": 'FROM python:3.12\nEXPOSE 8000\nCMD ["uvicorn", "main:app"]\n',
        },
        answers={"datastore:sqlite": "postgresql"},
    )
    assert out.report.is_deployable is True
    assert [d.engine for d in out.report.data_stores] == ["postgresql"]
    assert out.report.recommendation is not None
    assert out.report.recommendation.automated_by_cloudpilot is True
    plan = design_architecture(out.report, source_analysis_id=uuid.UUID(int=1))
    assert plan.automated is True


def test_stateless_and_worker_recommendations_align_with_architect_eligibility() -> None:
    stateless, _ = _run_analysis(
        {
            "requirements.txt": "fastapi==0.115.0\n",
            "Dockerfile": 'FROM python:3.12\nEXPOSE 8000\nCMD ["uvicorn", "main:app"]\n',
        }
    )
    assert stateless.report.recommendation is not None
    assert stateless.report.recommendation.automated_by_cloudpilot is False

    worker, _ = _run_analysis(
        {
            "requirements.txt": "celery==5.4.0\npsycopg==3.2.0\n",
            "Dockerfile": 'FROM python:3.12\nCMD ["celery", "-A", "tasks", "worker"]\n',
        }
    )
    assert worker.report.recommendation is not None
    assert worker.report.recommendation.automated_by_cloudpilot is False


def test_http_escalation_question_is_not_overwritten_by_generic_port_question() -> None:
    out, bundle = _run_analysis(
        {
            "go.mod": "module example.com/app\n\ngo 1.22\n",
            "main.go": "package main\nfunc main() {}\n",
            "Dockerfile": 'FROM golang:1.22\nENV PORT=3000\nENV HTTP_PORT=8080\nCMD ["./app"]\n',
        }
    )
    assert out.report.missing_info
    assert "3000" in out.report.missing_info[0].question
    assert "8080" in out.report.missing_info[0].question
    assert any(
        f.rule_id == "CP-XLAYER-005" and f.verification_status is EpistemicStatus.CONFLICTING
        for f in bundle.findings
    )


def test_aws_registry_and_deterministic_aws_and_cross_layer_rules() -> None:
    reg = default_aws_registry()
    assert reg.lookup_iac_type("aws_ecs_service") is not None
    assert reg.lookup_iac_type("AWS::RDS::DBInstance") is not None

    _, bundle = _run_analysis(
        {
            "requirements.txt": "fastapi==0.115.0\n",
            "main.py": (
                "from fastapi import FastAPI\nimport uvicorn\napp = FastAPI()\n"
                '@app.get("/healthz")\ndef h(): return {}\n'
            ),
            "Dockerfile": 'FROM python:3.12\nEXPOSE 9000\nCMD ["uvicorn", "main:app"]\n',
            "docker-compose.yml": ('services:\n  api:\n    build: .\n    ports: ["80:8080"]\n'),
            "infra/main.tf": (
                'resource "aws_vpc" "main" { cidr_block = "10.0.0.0/16" }\n'
                'resource "aws_subnet" "bad" {\n'
                "  vpc_id = aws_vpc.main.id\n"
                '  cidr_block = "192.168.1.0/24"\n'
                "}\n"
                'resource "aws_ecs_task_definition" "t" { cpu = 256\n memory = 999 }\n'
                'resource "aws_ecs_service" "s" {\n'
                "  network_configuration { assign_public_ip = false }\n"
                "}\n"
                'resource "aws_db_instance" "db" {\n'
                "  publicly_accessible = true\n"
                "  storage_encrypted = false\n"
                "  backup_retention_period = 0\n"
                "}\n"
                'resource "aws_iam_role_policy" "p" {\n'
                '  policy = jsonencode({ Statement = [{ Effect = "Allow", '
                'Action = "*", Resource = "*" }] })\n'
                "}\n"
                'resource "aws_lb_target_group" "tg" {\n'
                '  health_check { path = "/missing-health" }\n'
                "}\n"
            ),
        }
    )
    rule_ids = {f.rule_id for f in bundle.findings}
    assert "CP-XLAYER-001" in rule_ids  # FastAPI 8000 vs Dockerfile EXPOSE 9000
    assert "CP-XLAYER-002" in rule_ids  # /missing-health vs /healthz
    assert "CP-XLAYER-007" in rule_ids  # root user in Dockerfile
    assert "CP-AWS-NET-001" in rule_ids  # subnet CIDR outside VPC
    assert "CP-AWS-NET-003" in rule_ids  # private ECS without NAT/VPC endpoints
    assert "CP-AWS-NET-007" in rule_ids  # RDS publicly_accessible
    assert "CP-AWS-SEC-002" in rule_ids  # IAM *:*
    assert "CP-AWS-SEC-005" in rule_ids  # RDS unencrypted
    assert "CP-AWS-REL-002" in rule_ids  # RDS backup_retention_period=0
    assert "CP-AWS-COMP-001" in rule_ids  # Fargate cpu=256 memory=999
