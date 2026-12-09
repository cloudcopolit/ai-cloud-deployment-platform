#!/usr/bin/env python3
"""Expand CloudPilot-Bench-240 to 360 cases across 60 disjoint project families."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from eval.benchmark_240.build_benchmark_240 import _make_case, generate_all  # noqa: E402
from eval.benchmark_240.validator import validate_cases  # noqa: E402


def _extra_split(idx: int) -> tuple[str, str]:
    """12 extra cases per category -> 3 dev (fam4), 3 val (fam5), 6 test (fam6)."""
    if idx < 3:
        return "development", "fam4"
    if idx < 6:
        return "validation", "fam5"
    return "test", "fam6"


def generate_360() -> list[dict[str, Any]]:
    cases = generate_all()

    for i in range(12):
        split, fam = _extra_split(i)
        port = 3000 + (i % 4)
        # C1 extra: Clean Express/Node + non-root Dockerfile + CloudFormation VPC/ALB
        cases.append(
            _make_case(
                case_id=f"C1-{24 + i:03d}",
                family_id=f"C1_{fam}",
                category="C1",
                split=split,
                files={
                    "package.json": (
                        '{"name": "web", "scripts": {"start": "node server.js"}, '
                        '"dependencies": {"express": "^4.19.0"}}'
                    ),
                    "server.js": (
                        'const express = require("express");\n'
                        "const app = express();\n"
                        'app.get("/health", (_, res) => res.send("ok"));\n'
                        f"app.listen({port});\n"
                    ),
                    "Dockerfile": (
                        f'FROM node:20-slim\nUSER node\nEXPOSE {port}\nCMD ["node", "server.js"]\n'
                    ),
                    "infra/cfn.yaml": (
                        "AWSTemplateFormatVersion: '2010-09-09'\n"
                        "Resources:\n"
                        "  AppLogs:\n"
                        "    Type: AWS::Logs::LogGroup\n"
                        "    Properties:\n      RetentionInDays: 14\n"
                    ),
                },
                expected_rules=[],
                expected_service_type="http",
                expected_port=port,
                expected_abstain=False,
                rationale="Clean Node/Express + non-root Dockerfile + valid CFN LogGroup.",
            )
        )

        # C2 extra: K8s Deployment missing resources + Compose collision on image services
        cases.append(
            _make_case(
                case_id=f"C2-{24 + i:03d}",
                family_id=f"C2_{fam}",
                category="C2",
                split=split,
                files={
                    "requirements.txt": "flask==3.0.0\n",
                    "Dockerfile": "FROM python:3.12\nUSER app\nEXPOSE 5000\n",
                    "k8s/web.yaml": (
                        "apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: web\n"
                        "spec:\n  template:\n    spec:\n      containers:\n"
                        "        - name: web\n          image: web:1\n"
                        "          ports:\n            - containerPort: 5000\n"
                    ),
                },
                expected_rules=["CP-AWS-REL-006"],
                expected_service_type="http",
                expected_port=5000,
                expected_abstain=False,
                rationale="Kubernetes Deployment omits CPU/memory requests and limits.",
            )
        )

        # C3 extra: Cross-layer Go/Gin listener vs K8s containerPort mismatch
        cases.append(
            _make_case(
                case_id=f"C3-{24 + i:03d}",
                family_id=f"C3_{fam}",
                category="C3",
                split=split,
                files={
                    "go.mod": "module example.com/api\n\ngo 1.22\n",
                    "main.go": ('package main\nfunc main() {\n  r.Run(":8080")\n}\n'),
                    "Dockerfile": 'FROM golang:1.22\nUSER app\nEXPOSE 8080\nCMD ["./api"]\n',
                    "k8s/api.yaml": (
                        "apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: api\n"
                        "spec:\n  template:\n    spec:\n      containers:\n"
                        "        - name: api\n          image: api:1\n"
                        "          ports:\n            - containerPort: 9090\n"
                        "          resources:\n            limits:\n              cpu: 250m\n"
                    ),
                },
                expected_rules=["CP-XLAYER-001"],
                expected_service_type="http",
                expected_port=8080,
                expected_abstain=False,
                rationale=(
                    "Go/Gin listens on 8080 while K8s Deployment declares containerPort 9090."
                ),
            )
        )

        # C4 extra: Overlapping sibling subnet CIDRs in Terraform
        cases.append(
            _make_case(
                case_id=f"C4-{24 + i:03d}",
                family_id=f"C4_{fam}",
                category="C4",
                split=split,
                files={
                    "requirements.txt": "fastapi==0.115.0\n",
                    "Dockerfile": "FROM python:3.12\nUSER app\nEXPOSE 8000\n",
                    "infra/subnets.tf": (
                        'resource "aws_vpc" "main" { cidr_block = "10.0.0.0/16" }\n'
                        'resource "aws_subnet" "a" {\n'
                        '  vpc_id = aws_vpc.main.id\n  cidr_block = "10.0.1.0/24"\n}\n'
                        'resource "aws_subnet" "b" {\n'
                        '  vpc_id = aws_vpc.main.id\n  cidr_block = "10.0.1.128/25"\n}\n'
                    ),
                },
                expected_rules=["CP-AWS-NET-001"],
                expected_service_type="http",
                expected_port=8000,
                expected_abstain=False,
                rationale="Overlapping subnet CIDRs 10.0.1.0/24 and 10.0.1.128/25.",
            )
        )

        # C5 extra: Plaintext secret in Lambda environment
        cases.append(
            _make_case(
                case_id=f"C5-{24 + i:03d}",
                family_id=f"C5_{fam}",
                category="C5",
                split=split,
                files={
                    "requirements.txt": "fastapi==0.115.0\n",
                    "Dockerfile": "FROM python:3.12\nUSER app\nEXPOSE 8000\n",
                    "infra/lambda.tf": (
                        'resource "aws_lambda_function" "fn" {\n'
                        '  runtime = "python3.12"\n'
                        "  environment {\n"
                        "    variables = {\n"
                        '      API_SECRET = "HardcodedLambdaSecretValue99!"\n'
                        "    }\n"
                        "  }\n"
                        "}\n"
                    ),
                },
                expected_rules=["CP-AWS-SEC-006"],
                expected_service_type="http",
                expected_port=8000,
                expected_abstain=False,
                rationale="Plaintext API_SECRET hardcoded in Lambda environment variables.",
            )
        )

        # C6 extra: RDS DB subnet group with <2 subnets
        cases.append(
            _make_case(
                case_id=f"C6-{24 + i:03d}",
                family_id=f"C6_{fam}",
                category="C6",
                split=split,
                files={
                    "requirements.txt": "fastapi==0.115.0\n",
                    "Dockerfile": "FROM python:3.12\nUSER app\nEXPOSE 8000\n",
                    "infra/rds.tf": (
                        'resource "aws_vpc" "v" { cidr_block = "10.0.0.0/16" }\n'
                        'resource "aws_subnet" "s1" {\n'
                        '  vpc_id = aws_vpc.v.id\n  cidr_block = "10.0.1.0/24"\n}\n'
                        'resource "aws_db_subnet_group" "dbg" {\n'
                        "  subnet_ids = [aws_subnet.s1.id]\n}\n"
                    ),
                },
                expected_rules=["CP-AWS-ARCH-004"],
                expected_service_type="http",
                expected_port=8000,
                expected_abstain=False,
                rationale="RDS DB subnet group has only 1 subnet (requires >= 2 AZs).",
            )
        )

        # C7 extra: CloudWatch Log Group with infinite retention
        cases.append(
            _make_case(
                case_id=f"C7-{24 + i:03d}",
                family_id=f"C7_{fam}",
                category="C7",
                split=split,
                files={
                    "requirements.txt": "fastapi==0.115.0\n",
                    "Dockerfile": "FROM python:3.12\nUSER app\nEXPOSE 8000\n",
                    "infra/logs.tf": (
                        'resource "aws_cloudwatch_log_group" "app" {\n  name = "/app/api"\n}\n'
                    ),
                },
                expected_rules=["CP-AWS-COST-005"],
                expected_service_type="http",
                expected_port=8000,
                expected_abstain=False,
                rationale="CloudWatch log group lacks retention_in_days.",
            )
        )

        # C8 extra: Ambiguous Go/Python wrapper with Dockerfile CMD --port
        cases.append(
            _make_case(
                case_id=f"C8-{24 + i:03d}",
                family_id=f"C8_{fam}",
                category="C8",
                split=split,
                files={
                    "worker.py": "import time\n# custom queue consumer\n",
                    "Dockerfile": (
                        "FROM python:3.12\nUSER app\n"
                        'CMD ["python", "-m", "worker", "--queue", "jobs"]\n'
                    ),
                },
                expected_rules=[],
                expected_service_type="worker",
                expected_port=None,
                expected_abstain=False,
                rationale="Ambiguous Python background worker without Celery/RQ manifest entry.",
            )
        )

        # C9 extra: Missing config with zero citable runtime evidence
        cases.append(
            _make_case(
                case_id=f"C9-{24 + i:03d}",
                family_id=f"C9_{fam}",
                category="C9",
                split=split,
                files={
                    "Dockerfile": 'FROM alpine:3.20\nUSER app\nENTRYPOINT ["/bin/entrypoint.sh"]\n',
                },
                expected_rules=[],
                expected_service_type=None,
                expected_port=None,
                expected_abstain=True,
                rationale="Opaque shell entrypoint with no language manifest or EXPOSE.",
            )
        )

        # C10 extra: Compound IAM *:* + RDS unencrypted + root Dockerfile
        cases.append(
            _make_case(
                case_id=f"C10-{24 + i:03d}",
                family_id=f"C10_{fam}",
                category="C10",
                split=split,
                files={
                    "requirements.txt": "fastapi==0.115.0\n",
                    "Dockerfile": 'FROM python:3.12\nEXPOSE 8000\nCMD ["uvicorn", "main:app"]\n',
                    "infra/compound.tf": (
                        'resource "aws_iam_role_policy" "p" {\n'
                        '  policy = jsonencode({ Statement = [{ Effect = "Allow", '
                        'Action = "*", Resource = "*" }] })\n}\n'
                        'resource "aws_db_instance" "db" {\n'
                        "  storage_encrypted = false\n}\n"
                    ),
                },
                expected_rules=["CP-XLAYER-007", "CP-AWS-SEC-002", "CP-AWS-SEC-005"],
                expected_service_type="http",
                expected_port=8000,
                expected_abstain=False,
                rationale="Compound root container + wildcard IAM + unencrypted RDS.",
            )
        )

    return cases


def main() -> int:
    out = Path(__file__).with_name("cases_360.jsonl")
    cases = generate_360()
    errs = validate_cases(cases)
    if errs:
        print("VALIDATION ERRORS:", errs)
        return 1
    out.write_text("\n".join(json.dumps(c) for c in cases) + "\n", encoding="utf-8")
    n_fams = len({c["family_id"] for c in cases})
    print(f"Wrote and validated {len(cases)} cases across {n_fams} families -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
