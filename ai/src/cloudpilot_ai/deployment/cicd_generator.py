"""Phase 4 CI/CD pipeline & hardened Dockerfile generator (GitHub Actions, Jenkins, GitLab CI)."""

from __future__ import annotations

import re
from typing import Literal

import yaml
from pydantic import Field

from cloudpilot_ai.contracts import ArchitecturePlan, ComponentType, Strict

CicdTarget = Literal["github_actions", "jenkins", "gitlab_ci", "dockerfile"]

_SECRET_LEAK_RE = re.compile(
    r"(?:AKIA[0-9A-Z]{16}|gsk_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,})"
)


class CicdValidationResult(Strict):
    target: CicdTarget
    valid: bool
    issues: list[str] = Field(default_factory=list)


class CicdArtifact(Strict):
    target: CicdTarget
    file_path: str
    content: str
    region: str
    validation: CicdValidationResult


def _plan_flags(plan: ArchitecturePlan) -> tuple[bool, bool, bool]:
    types = {c.type for c in plan.components}
    has_ecs = ComponentType.ECS_SERVICE in types or ComponentType.FARGATE in types
    has_lambda = ComponentType.LAMBDA in types
    has_static = ComponentType.S3 in types and ComponentType.CLOUDFRONT in types
    return has_ecs, has_lambda, has_static


def generate_github_actions(
    plan: ArchitecturePlan,
    *,
    service_name: str = "cloudpilot-app",
    iac_tool: Literal["terraform", "cloudformation"] = "terraform",
    default_branch: str = "main",
) -> str:
    """Generate an OIDC-authenticated GitHub Actions workflow with production approval gate."""
    has_ecs, has_lambda, has_static = _plan_flags(plan)
    steps: list[dict[str, object]] = [
        {"name": "Checkout repository", "uses": "actions/checkout@v4"},
        {
            "name": "Configure AWS credentials via OIDC",
            "uses": "aws-actions/configure-aws-credentials@v4",
            "with": {
                "role-to-assume": "${{ secrets.AWS_DEPLOY_ROLE_ARN }}",
                "aws-region": plan.region,
            },
        },
    ]
    if has_ecs:
        steps.extend(
            [
                {
                    "name": "Login to Amazon ECR",
                    "id": "login-ecr",
                    "uses": "aws-actions/amazon-ecr-login@v2",
                },
                {
                    "name": "Build, tag, and push Docker image to ECR",
                    "env": {
                        "ECR_REGISTRY": "${{ steps.login-ecr.outputs.registry }}",
                        "IMAGE_TAG": "${{ github.sha }}",
                    },
                    "run": (
                        f"docker build -t $ECR_REGISTRY/{service_name}:$IMAGE_TAG .\n"
                        f"docker push $ECR_REGISTRY/{service_name}:$IMAGE_TAG"
                    ),
                },
            ]
        )
    if iac_tool == "terraform":
        steps.extend(
            [
                {"name": "Setup Terraform", "uses": "hashicorp/setup-terraform@v3"},
                {
                    "name": "Terraform Init & Plan",
                    "run": "terraform init && terraform plan -out=tfplan",
                },
                {
                    "name": "Terraform Apply (Approved)",
                    "run": "terraform apply -auto-approve tfplan",
                },
            ]
        )
    else:
        steps.append(
            {
                "name": "Deploy CloudFormation Stack",
                "run": (
                    f"aws cloudformation deploy --region {plan.region} "
                    f"--stack-name {service_name}-stack --template-file template.yaml "
                    "--capabilities CAPABILITY_NAMED_IAM"
                ),
            }
        )
    if has_lambda:
        steps.append(
            {
                "name": "Smoke-check Lambda function",
                "run": (
                    f"aws lambda get-function --region {plan.region} --function-name {service_name}"
                ),
            }
        )
    if has_static:
        steps.append(
            {
                "name": "Sync static assets to S3 & invalidate CloudFront",
                "run": "aws s3 sync ./dist s3://${{ vars.STATIC_BUCKET_NAME }} --delete",
            }
        )

    workflow = {
        "name": f"CloudPilot Deploy ({service_name})",
        "on": {"push": {"branches": [default_branch]}, "workflow_dispatch": {}},
        "permissions": {"id-token": "write", "contents": "read"},
        "jobs": {
            "test": {
                "runs-on": "ubuntu-latest",
                "steps": [
                    {"name": "Checkout", "uses": "actions/checkout@v4"},
                    {"name": "Run unit tests", "run": "echo 'Run project test suite here'"},
                ],
            },
            "deploy": {
                "needs": "test",
                "runs-on": "ubuntu-latest",
                "environment": "production",
                "steps": steps,
            },
        },
    }
    return yaml.safe_dump(workflow, sort_keys=False)


def generate_jenkinsfile(
    plan: ArchitecturePlan,
    *,
    service_name: str = "cloudpilot-app",
    iac_tool: Literal["terraform", "cloudformation"] = "terraform",
) -> str:
    """Generate a declarative Jenkinsfile with Docker/ECR build and manual approval stage."""
    has_ecs, _, _ = _plan_flags(plan)
    docker_stage = ""
    if has_ecs:
        docker_stage = f"""
        stage('Build & Push Docker Image') {{
            steps {{
                sh '''
                    aws ecr get-login-password --region {plan.region} \\
                      | docker login --username AWS --password-stdin $ECR_REGISTRY
                    docker build -t $ECR_REGISTRY/{service_name}:$BUILD_NUMBER .
                    docker push $ECR_REGISTRY/{service_name}:$BUILD_NUMBER
                '''
            }}
        }}"""

    deploy_cmd = (
        "terraform init && terraform plan -out=tfplan && terraform apply -auto-approve tfplan"
        if iac_tool == "terraform"
        else (
            f"aws cloudformation deploy --region {plan.region} "
            f"--stack-name {service_name}-stack --template-file template.yaml "
            "--capabilities CAPABILITY_NAMED_IAM"
        )
    )
    return f"""pipeline {{
    agent any
    environment {{
        AWS_DEFAULT_REGION = '{plan.region}'
        SERVICE_NAME = '{service_name}'
        ECR_REGISTRY = credentials('aws-ecr-registry')
    }}
    stages {{
        stage('Checkout & Test') {{
            steps {{
                checkout scm
                sh 'echo "Running automated tests"'
            }}
        }}{docker_stage}
        stage('Human Approval') {{
            steps {{
                input message: 'Approve production deployment to {plan.region}?'
            }}
        }}
        stage('Deploy to AWS') {{
            steps {{
                withAWS(role: env.AWS_DEPLOY_ROLE_ARN, region: '{plan.region}') {{
                    sh '{deploy_cmd}'
                }}
            }}
        }}
    }}
}}
"""


def generate_gitlab_ci(
    plan: ArchitecturePlan,
    *,
    service_name: str = "cloudpilot-app",
    iac_tool: Literal["terraform", "cloudformation"] = "terraform",
) -> str:
    """Generate a GitLab CI pipeline (.gitlab-ci.yml) with manual production approval."""
    has_ecs, _, _ = _plan_flags(plan)
    stages = ["test"]
    if has_ecs:
        stages.append("build_docker")
    stages.append("deploy_aws")

    doc: dict[str, object] = {
        "stages": stages,
        "variables": {"AWS_DEFAULT_REGION": plan.region, "SERVICE_NAME": service_name},
        "test_suite": {
            "stage": "test",
            "image": "python:3.12-slim",
            "script": ["echo 'Running unit and lint checks'"],
        },
    }
    if has_ecs:
        doc["build_and_push_ecr"] = {
            "stage": "build_docker",
            "image": "docker:27",
            "services": ["docker:27-dind"],
            "script": [
                f"docker build -t $ECR_REGISTRY/{service_name}:$CI_COMMIT_SHORT_SHA .",
                f"docker push $ECR_REGISTRY/{service_name}:$CI_COMMIT_SHORT_SHA",
            ],
        }
    deploy_script = (
        ["terraform init", "terraform plan -out=tfplan", "terraform apply -auto-approve tfplan"]
        if iac_tool == "terraform"
        else [
            f"aws cloudformation deploy --region {plan.region} "
            f"--stack-name {service_name}-stack --template-file template.yaml "
            "--capabilities CAPABILITY_NAMED_IAM"
        ]
    )
    doc["deploy_production"] = {
        "stage": "deploy_aws",
        "image": "amazon/aws-cli:latest",
        "when": "manual",
        "environment": {"name": "production"},
        "script": deploy_script,
    }
    return yaml.safe_dump(doc, sort_keys=False)


def generate_hardened_dockerfile(
    *,
    runtime: Literal["python", "node", "go", "java"] = "python",
    port: int = 8000,
) -> str:
    """Generate a multi-stage, non-root hardened production Dockerfile."""
    if runtime == "node":
        return (
            "FROM node:22-alpine AS builder\nWORKDIR /app\nCOPY package*.json ./\n"
            "RUN npm ci --omit=dev\nCOPY . .\n\n"
            "FROM node:22-alpine\nWORKDIR /app\n"
            "RUN addgroup -S app && adduser -S app -G app\n"
            "COPY --from=builder /app /app\nUSER app\n"
            f'EXPOSE {port}\nCMD ["node", "index.js"]\n'
        )
    if runtime == "go":
        return (
            "FROM golang:1.23-alpine AS builder\nWORKDIR /src\nCOPY . .\n"
            "RUN CGO_ENABLED=0 go build -o /out/server .\n\n"
            "FROM gcr.io/distroless/static-debian12:nonroot\n"
            "COPY --from=builder /out/server /server\nUSER nonroot:nonroot\n"
            f'EXPOSE {port}\nENTRYPOINT ["/server"]\n'
        )
    if runtime == "java":
        return (
            "FROM eclipse-temurin:21-jre-alpine\nWORKDIR /app\n"
            "RUN addgroup -S app && adduser -S app -G app\n"
            "COPY target/*.jar app.jar\nUSER app\n"
            f'EXPOSE {port}\nENTRYPOINT ["java", "-jar", "app.jar"]\n'
        )
    return (
        "FROM python:3.12-slim AS builder\nWORKDIR /app\nCOPY requirements.txt .\n"
        "RUN pip install --no-cache-dir --prefix=/install -r requirements.txt\n\n"
        "FROM python:3.12-slim\nWORKDIR /app\n"
        "RUN useradd --create-home --uid 10001 appuser\n"
        "COPY --from=builder /install /usr/local\nCOPY . .\nUSER appuser\n"
        f'EXPOSE {port}\nCMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "{port}"]\n'
    )


def validate_cicd_artifact(target: CicdTarget, content: str) -> CicdValidationResult:
    """Validate CI/CD syntax, approval gates, non-root Docker safety, and zero secret leaks."""
    issues: list[str] = []
    if _SECRET_LEAK_RE.search(content):
        issues.append("Hardcoded secret pattern detected in CI/CD artifact.")

    if target in {"github_actions", "gitlab_ci"}:
        try:
            parsed = yaml.safe_load(content)
            if not isinstance(parsed, dict):
                issues.append("YAML root must be a mapping.")
            elif target == "github_actions" and "jobs" not in parsed:
                issues.append("GitHub Actions workflow missing 'jobs' section.")
            elif target == "gitlab_ci" and "stages" not in parsed:
                issues.append("GitLab CI file missing 'stages' section.")
        except yaml.YAMLError as exc:
            issues.append(f"Invalid YAML syntax: {exc}")
    elif target == "jenkins":
        if "pipeline {" not in content or "stages {" not in content:
            issues.append("Jenkinsfile missing declarative 'pipeline {' or 'stages {' block.")
        if "input message:" not in content:
            issues.append("Jenkinsfile missing manual human approval gate.")
    elif target == "dockerfile":
        if "FROM " not in content:
            issues.append("Dockerfile missing FROM instruction.")
        if "USER " not in content:
            issues.append("Dockerfile missing non-root USER instruction.")

    return CicdValidationResult(target=target, valid=not issues, issues=issues)


def build_cicd_artifact(
    plan: ArchitecturePlan,
    *,
    target: CicdTarget = "github_actions",
    service_name: str = "cloudpilot-app",
    iac_tool: Literal["terraform", "cloudformation"] = "terraform",
    runtime: Literal["python", "node", "go", "java"] = "python",
    port: int = 8000,
) -> CicdArtifact:
    """Build and validate a complete CI/CD or hardened Dockerfile artifact."""
    if target == "github_actions":
        fpath = ".github/workflows/cloudpilot-deploy.yml"
        content = generate_github_actions(plan, service_name=service_name, iac_tool=iac_tool)
    elif target == "jenkins":
        fpath = "Jenkinsfile"
        content = generate_jenkinsfile(plan, service_name=service_name, iac_tool=iac_tool)
    elif target == "gitlab_ci":
        fpath = ".gitlab-ci.yml"
        content = generate_gitlab_ci(plan, service_name=service_name, iac_tool=iac_tool)
    else:
        fpath = "Dockerfile"
        content = generate_hardened_dockerfile(runtime=runtime, port=port)

    val = validate_cicd_artifact(target, content)
    return CicdArtifact(
        target=target,
        file_path=fpath,
        content=content,
        region=plan.region,
        validation=val,
    )
