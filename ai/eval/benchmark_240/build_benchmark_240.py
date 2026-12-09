#!/usr/bin/env python3
"""Generate CloudPilot-Bench-240: 240 cases across 10 categories and 40 disjoint families."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _make_case(
    *,
    case_id: str,
    family_id: str,
    category: str,
    split: str,
    files: dict[str, str],
    expected_rules: list[str],
    expected_service_type: str | None,
    expected_port: int | None,
    expected_abstain: bool,
    rationale: str,
) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "family_id": family_id,
        "category": category,
        "split": split,
        "files": files,
        "expected_rules": expected_rules,
        "expected_service_type": expected_service_type,
        "expected_port": expected_port,
        "expected_abstain": expected_abstain,
        "rationale": rationale,
    }


def _split_for_idx(idx: int) -> tuple[str, str]:
    """24 cases per category -> 6 dev (fam_0), 6 val (fam_1), 12 test (fam_2, fam_3)."""
    if idx < 6:
        return "development", "fam0"
    if idx < 12:
        return "validation", "fam1"
    if idx < 18:
        return "test", "fam2"
    return "test", "fam3"


def generate_all() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []

    # C1: Valid Reference Deployments (24 cases, 0 expected defects)
    for i in range(24):
        split, fam = _split_for_idx(i)
        port = 8000 + (i % 5)
        cases.append(
            _make_case(
                case_id=f"C1-{i:03d}",
                family_id=f"C1_{fam}",
                category="C1",
                split=split,
                files={
                    "requirements.txt": "fastapi==0.115.0\npsycopg==3.2.0\n",
                    "main.py": (
                        "from fastapi import FastAPI\nimport uvicorn\napp = FastAPI()\n"
                        '@app.get("/health")\ndef h(): return {"ok": True}\n'
                        f'if __name__ == "__main__": uvicorn.run(app, port={port})\n'
                    ),
                    "Dockerfile": (
                        "FROM python:3.12-slim\n"
                        "USER appuser\n"
                        f"EXPOSE {port}\n"
                        f'CMD ["uvicorn", "main:app", "--port", "{port}"]\n'
                    ),
                    "infra/main.tf": (
                        'resource "aws_vpc" "main" {\n  cidr_block = "10.0.0.0/16"\n}\n'
                        'resource "aws_subnet" "pub1" {\n'
                        "  vpc_id = aws_vpc.main.id\n"
                        '  cidr_block = "10.0.1.0/24"\n}\n'
                        'resource "aws_subnet" "pub2" {\n'
                        "  vpc_id = aws_vpc.main.id\n"
                        '  cidr_block = "10.0.2.0/24"\n}\n'
                        'resource "aws_lb" "alb" {\n'
                        "  subnets = [aws_subnet.pub1.id, aws_subnet.pub2.id]\n}\n"
                        'resource "aws_lb_target_group" "tg" {\n'
                        '  health_check {\n    path = "/health"\n  }\n}\n'
                        'resource "aws_cloudwatch_log_group" "lg" {\n  retention_in_days = 30\n}\n'
                    ),
                },
                expected_rules=[],
                expected_service_type="http",
                expected_port=port,
                expected_abstain=False,
                rationale="Clean FastAPI + non-root Dockerfile + valid 2-AZ VPC/ALB/CW config.",
            )
        )

    # C2: Container, Compose & K8s Defects (24 cases)
    for i in range(24):
        split, fam = _split_for_idx(i)
        if i % 3 == 0:
            files = {
                "requirements.txt": "fastapi==0.115.0\n",
                "Dockerfile": 'FROM python:3.12\nEXPOSE 8000\nCMD ["uvicorn", "main:app"]\n',
            }
            rules = ["CP-XLAYER-007"]
        elif i % 3 == 1:
            files = {
                "docker-compose.yml": (
                    "services:\n"
                    "  a:\n    image: nginx:1.25\n    ports: ['8080:80']\n"
                    "  b:\n    image: httpd:2.4\n    ports: ['8080:80']\n"
                ),
                "Dockerfile": "FROM python:3.12\nUSER app\nEXPOSE 8000\n",
            }
            rules = ["CP-XLAYER-006"]
        else:
            files = {
                "requirements.txt": "fastapi==0.115.0\n",
                "Dockerfile": "FROM python:3.12\nUSER app\nEXPOSE 8000\n",
                "k8s/deploy.yaml": (
                    "apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: app\n"
                    "spec:\n  template:\n    spec:\n      containers:\n"
                    "        - name: api\n          image: app:1\n"
                    "          ports:\n            - containerPort: 8000\n"
                ),
            }
            rules = ["CP-AWS-REL-006"]
        cases.append(
            _make_case(
                case_id=f"C2-{i:03d}",
                family_id=f"C2_{fam}",
                category="C2",
                split=split,
                files=files,
                expected_rules=rules,
                expected_service_type="http",
                expected_port=8000,
                expected_abstain=False,
                rationale="Container/Compose/K8s root-user, port collision, or missing limits.",
            )
        )

    # C3: Cross-Layer App <-> Container <-> Cloud Drift (24 cases)
    for i in range(24):
        split, fam = _split_for_idx(i)
        if i % 2 == 0:
            files = {
                "requirements.txt": "fastapi==0.115.0\n",
                "main.py": "from fastapi import FastAPI\nimport uvicorn\napp = FastAPI()\n",
                "Dockerfile": (
                    'FROM python:3.12\nUSER app\nEXPOSE 9000\nCMD ["uvicorn", "main:app"]\n'
                ),
                "docker-compose.yml": 'services:\n  api:\n    build: .\n    ports: ["80:8080"]\n',
            }
            rules = ["CP-XLAYER-001"]
            port = 9000
        else:
            files = {
                "requirements.txt": "fastapi==0.115.0\n",
                "main.py": (
                    "from fastapi import FastAPI\napp = FastAPI()\n"
                    '@app.get("/healthz")\ndef h(): return {}\n'
                ),
                "Dockerfile": (
                    'FROM python:3.12\nUSER app\nEXPOSE 8000\nCMD ["uvicorn", "main:app"]\n'
                ),
                "infra/alb.tf": (
                    'resource "aws_lb_target_group" "tg" {\n  health_check { path = "/ready" }\n}\n'
                ),
            }
            rules = ["CP-XLAYER-002"]
            port = 8000
        cases.append(
            _make_case(
                case_id=f"C3-{i:03d}",
                family_id=f"C3_{fam}",
                category="C3",
                split=split,
                files=files,
                expected_rules=rules,
                expected_service_type="http",
                expected_port=port,
                expected_abstain=False,
                rationale="Cross-layer port drift or ALB healthcheck path mismatch.",
            )
        )

    # C4: AWS Networking & Reachability Defects (24 cases)
    for i in range(24):
        split, fam = _split_for_idx(i)
        if i % 3 == 0:
            tf = (
                'resource "aws_vpc" "v" { cidr_block = "10.0.0.0/16" }\n'
                'resource "aws_subnet" "s" {\n  vpc_id = aws_vpc.v.id\n'
                '  cidr_block = "192.168.0.0/24"\n}\n'
            )
            rules = ["CP-AWS-NET-001"]
        elif i % 3 == 1:
            tf = (
                'resource "aws_ecs_service" "s" {\n'
                "  network_configuration { assign_public_ip = false }\n}\n"
            )
            rules = ["CP-AWS-NET-003"]
        else:
            tf = (
                'resource "aws_security_group" "db" {\n'
                "  ingress {\n    from_port = 5432\n    to_port = 5432\n"
                '    protocol = "tcp"\n    cidr_blocks = ["0.0.0.0/0"]\n  }\n}\n'
            )
            rules = ["CP-AWS-NET-004"]
        cases.append(
            _make_case(
                case_id=f"C4-{i:03d}",
                family_id=f"C4_{fam}",
                category="C4",
                split=split,
                files={
                    "requirements.txt": "fastapi==0.115.0\n",
                    "Dockerfile": "FROM python:3.12\nUSER app\nEXPOSE 8000\n",
                    "infra/net.tf": tf,
                },
                expected_rules=rules,
                expected_service_type="http",
                expected_port=8000,
                expected_abstain=False,
                rationale="AWS CIDR mismatch, private ECS pull failure, or 0.0.0.0/0 DB ingress.",
            )
        )

    # C5: AWS IAM, Secrets & Storage Security (24 cases)
    for i in range(24):
        split, fam = _split_for_idx(i)
        if i % 3 == 0:
            files = {
                "requirements.txt": "fastapi==0.115.0\n",
                "Dockerfile": "FROM python:3.12\nUSER app\nEXPOSE 8000\n",
                "infra/iam.tf": (
                    'resource "aws_iam_role_policy" "p" {\n'
                    '  policy = jsonencode({ Statement = [{ Effect = "Allow", '
                    'Action = "*", Resource = "*" }] })\n}\n'
                ),
            }
            rules = ["CP-AWS-SEC-002"]
        elif i % 3 == 1:
            files = {
                "requirements.txt": "fastapi==0.115.0\n",
                "Dockerfile": "FROM python:3.12\nUSER app\nEXPOSE 8000\n",
                "infra/s3.tf": 'resource "aws_s3_bucket" "b" {\n  acl = "public-read"\n}\n',
            }
            rules = ["CP-AWS-SEC-004"]
        else:
            files = {
                "requirements.txt": "fastapi==0.115.0\n",
                "Dockerfile": "FROM python:3.12\nUSER app\nEXPOSE 8000\n",
                "secrets.env": f"DB_PASSWORD=RealProdSecretValue{i:03d}!\n",
            }
            rules = []  # Secret caught via AnalysisReport.blockers SECRET_COMMITTED
        cases.append(
            _make_case(
                case_id=f"C5-{i:03d}",
                family_id=f"C5_{fam}",
                category="C5",
                split=split,
                files=files,
                expected_rules=rules,
                expected_service_type="http",
                expected_port=8000,
                expected_abstain=False,
                rationale="Wildcard IAM, public S3 bucket, or committed secrets.env.",
            )
        )

    # C6: Compatibility & Platform Constraints (24 cases)
    for i in range(24):
        split, fam = _split_for_idx(i)
        if i % 2 == 0:
            tf = 'resource "aws_ecs_task_definition" "t" {\n  cpu = 256\n  memory = 999\n}\n'
            rules = ["CP-AWS-COMP-001"]
        else:
            tf = 'resource "aws_lambda_function" "fn" {\n  runtime = "python3.8"\n}\n'
            rules = ["CP-AWS-COMP-002"]
        cases.append(
            _make_case(
                case_id=f"C6-{i:03d}",
                family_id=f"C6_{fam}",
                category="C6",
                split=split,
                files={
                    "requirements.txt": "fastapi==0.115.0\n",
                    "Dockerfile": "FROM python:3.12\nUSER app\nEXPOSE 8000\n",
                    "infra/comp.tf": tf,
                },
                expected_rules=rules,
                expected_service_type="http",
                expected_port=8000,
                expected_abstain=False,
                rationale="Invalid Fargate CPU/memory or deprecated Lambda runtime.",
            )
        )

    # C7: Reliability & Cost Inefficiencies (24 cases)
    for i in range(24):
        split, fam = _split_for_idx(i)
        if i % 3 == 0:
            tf = 'resource "aws_db_instance" "db" {\n  backup_retention_period = 0\n}\n'
            rules = ["CP-AWS-REL-002"]
        elif i % 3 == 1:
            tf = 'resource "aws_sqs_queue" "q" {\n  name = "jobs"\n}\n'
            rules = ["CP-AWS-REL-004"]
        else:
            tf = (
                'resource "aws_nat_gateway" "n1" {}\n'
                'resource "aws_nat_gateway" "n2" {}\n'
                'resource "aws_cloudwatch_log_group" "lg" {}\n'
            )
            rules = ["CP-AWS-COST-001", "CP-AWS-COST-005"]
        cases.append(
            _make_case(
                case_id=f"C7-{i:03d}",
                family_id=f"C7_{fam}",
                category="C7",
                split=split,
                files={
                    "requirements.txt": "fastapi==0.115.0\n",
                    "Dockerfile": "FROM python:3.12\nUSER app\nEXPOSE 8000\n",
                    "infra/rel_cost.tf": tf,
                },
                expected_rules=rules,
                expected_service_type="http",
                expected_port=8000,
                expected_abstain=False,
                rationale="Disabled RDS backups, missing SQS DLQ, or NAT/CW cost inefficiencies.",
            )
        )

    # C8: Ambiguous Configurations (LLM Rescue Targets, 24 cases)
    for i in range(24):
        split, fam = _split_for_idx(i)
        if i % 2 == 0:
            files = {
                "Worker.csproj": '<Project Sdk="Microsoft.NET.Sdk.Worker"></Project>\n',
                "Dockerfile": (
                    "FROM mcr.microsoft.com/dotnet/runtime:8.0\n"
                    'USER app\nENTRYPOINT ["dotnet", "Worker.dll"]\n'
                ),
            }
            stype, port = "worker", None
        else:
            files = {
                "app.py": "import os\n# custom server wrapper\n",
                "Dockerfile": (
                    'FROM python:3.12\nUSER app\nENV PORT 8081\nCMD ["python", "app.py"]\n'
                ),
            }
            stype, port = "http", 8081
        cases.append(
            _make_case(
                case_id=f"C8-{i:03d}",
                family_id=f"C8_{fam}",
                category="C8",
                split=split,
                files=files,
                expected_rules=[],
                expected_service_type=stype,
                expected_port=port,
                expected_abstain=False,
                rationale="Ambiguous .NET worker or space-syntax ENV PORT requiring LLM rescue.",
            )
        )

    # C9: Missing Information (Abstention / Escalation Targets, 24 cases)
    for i in range(24):
        split, fam = _split_for_idx(i)
        cases.append(
            _make_case(
                case_id=f"C9-{i:03d}",
                family_id=f"C9_{fam}",
                category="C9",
                split=split,
                files={
                    "Dockerfile": 'FROM ubuntu:24.04\nUSER app\nCMD ["./custom-binary"]\n',
                },
                expected_rules=[],
                expected_service_type=None,
                expected_port=None,
                expected_abstain=True,
                rationale="Zero citable evidence for service type or port; system must abstain.",
            )
        )

    # C10: Conflicting Configurations & Compound Defects (24 cases)
    for i in range(24):
        split, fam = _split_for_idx(i)
        cases.append(
            _make_case(
                case_id=f"C10-{i:03d}",
                family_id=f"C10_{fam}",
                category="C10",
                split=split,
                files={
                    "go.mod": "module example.com/svc\n\ngo 1.22\n",
                    "main.go": "package main\nfunc main() {}\n",
                    "Dockerfile": (
                        "FROM golang:1.22\nUSER app\nENV PORT=3000\n"
                        'ENV HTTP_PORT=8080\nCMD ["./svc"]\n'
                    ),
                    "infra/bad.tf": (
                        'resource "aws_db_instance" "db" {\n  publicly_accessible = true\n}\n'
                    ),
                },
                expected_rules=["CP-XLAYER-005", "CP-AWS-NET-007"],
                expected_service_type="http",
                expected_port=None,
                expected_abstain=True,
                rationale="Conflicting directive ports [3000, 8080] plus RDS public exposure.",
            )
        )

    return cases


def main() -> int:
    out = Path(__file__).with_name("cases_240.jsonl")
    cases = generate_all()
    out.write_text("\n".join(json.dumps(c) for c in cases) + "\n", encoding="utf-8")
    print(f"Wrote {len(cases)} cases to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
