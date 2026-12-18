"""Phase 4 CI/CD pipeline & hardened Dockerfile generator (GitHub Actions, Jenkins, GitLab CI)."""

from __future__ import annotations

import re
from typing import Any, Literal

import yaml
from pydantic import Field

from cloudpilot_ai.contracts import ArchitecturePlan, ComponentType, Strict
from cloudpilot_ai.deployment.cfn_generator import _pascal_id
from cloudpilot_ai.deployment.deployment_binding import EcsBinding, ecs_bindings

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
    has_ecs = ComponentType.ECS_SERVICE in types
    has_lambda = ComponentType.LAMBDA in types
    has_static = ComponentType.S3 in types and ComponentType.CLOUDFRONT in types
    return has_ecs, has_lambda, has_static


def _build_commands(bindings: dict[str, EcsBinding], tag: str) -> list[str]:
    commands = []
    by_repository = {binding.repository: binding for binding in bindings.values()}
    for binding in by_repository.values():
        image = f'"$ECR_REGISTRY/{binding.repository}:{tag}"'
        commands.extend(
            [
                f"docker buildx build --platform {binding.platform} --load -t {image} "
                f'"{binding.build_context}"',
                f"docker push {image}",
            ]
        )
    return commands


def _iac_args(
    bindings: dict[str, EcsBinding],
    *,
    tool: str,
    tag: str,
    use_digest: bool = False,
) -> str:
    if tool == "terraform":
        return "".join(
            f' -var "{(binding.tf_image_digest if use_digest else binding.tf_image_tag)}={tag}"'
            for binding in bindings.values()
        )
    overrides = " ".join(
        f'"{(binding.image_digest_parameter(_pascal_id(binding.service)) if use_digest else binding.image_parameter(_pascal_id(binding.service)))}={tag}"'  # noqa: E501
        for binding in bindings.values()
    )
    return f" --parameter-overrides {overrides}" if overrides else ""


def _wait_commands(bindings: dict[str, EcsBinding], region: str) -> list[str]:
    return [
        f"aws ecs wait services-stable --region {region} "
        f"--cluster {binding.cluster} --services {binding.service}"
        for binding in bindings.values()
    ]


def _validated_workflow_inputs(service_name: str, region: str) -> None:
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", service_name):
        raise ValueError("Invalid CI stack/service name")
    if not re.fullmatch(r"[a-z]{2}(?:-[a-z]+)+-[0-9]+", region):
        raise ValueError("Invalid AWS region")


def generate_github_actions(
    plan: ArchitecturePlan,
    *,
    service_name: str = "cloudpilot-app",
    iac_tool: Literal["terraform", "cloudformation"] = "terraform",
    default_branch: str = "main",
    include_staging: bool = False,
    health_check_mode: Literal["http", "none"] = "http",
) -> str:
    """Generate OIDC CI/CD; staging builds once and production promotes its digest."""
    _validated_workflow_inputs(service_name, plan.region)
    has_ecs, has_lambda, has_static = _plan_flags(plan)
    bindings = ecs_bindings(plan)
    tag = "$GITHUB_SHA"
    if include_staging and not has_ecs:
        raise ValueError("Staging digest promotion currently requires at least one ECS service.")
    if include_staging and len({binding.repository for binding in bindings.values()}) > 1:
        raise ValueError(
            "Staging digest promotion currently requires one ECS image repository; "
            "generate per-service digest outputs before enabling it for a multi-service plan."
        )

    def oidc_steps(role_arn_key: str = "AWS_DEPLOY_ROLE_ARN") -> list[dict[str, object]]:
        return [
            {
                "name": "Checkout repository",
                "uses": "actions/checkout@v4",
                "with": {"persist-credentials": False},
            },
            {
                "name": "Configure AWS credentials via OIDC",
                "uses": "aws-actions/configure-aws-credentials@v4",
                "with": {
                    "role-to-assume": f"${{{{ secrets.{role_arn_key} }}}}",
                    "aws-region": plan.region,
                    "role-duration-seconds": 900,
                },
            },
        ]

    def environment_steps(
        environment: str,
        image_ref: str,
        *,
        use_digest: bool = False,
        role_arn_key: str = "AWS_DEPLOY_ROLE_ARN",
    ) -> list[dict[str, object]]:
        steps = oidc_steps(role_arn_key)
        iac_args = _iac_args(bindings, tool=iac_tool, tag=image_ref, use_digest=use_digest)
        if has_ecs and image_ref == tag:
            if any(binding.architecture == "ARM64" for binding in bindings.values()):
                steps.append({"uses": "docker/setup-qemu-action@v3"})
            steps.extend(
                [
                    {"uses": "docker/setup-buildx-action@v3"},
                    {
                        "name": "Login to Amazon ECR",
                        "id": "login-ecr",
                        "uses": "aws-actions/amazon-ecr-login@v2",
                    },
                    {
                        "name": "Build and push image",
                        "env": {"ECR_REGISTRY": "${{ steps.login-ecr.outputs.registry }}"},
                        "run": "\n".join(_build_commands(bindings, tag)),
                    },
                ]
            )
        if iac_tool == "terraform":
            steps.extend(
                [
                    {"name": "Setup Terraform", "uses": "hashicorp/setup-terraform@v3"},
                    {
                        "name": f"Terraform plan {environment}",
                        "run": (
                            "terraform init && "
                            f"terraform workspace select -or-create {environment} && "
                            "terraform plan -out=tfplan "
                            f"-var=deployment_environment={environment}{iac_args}"
                        ),
                    },
                    {
                        "name": f"Terraform apply {environment}",
                        "run": "terraform apply -auto-approve tfplan",
                    },
                ]
            )
        else:
            cfn_overrides = f" --parameter-overrides Environment={environment}" + (
                " " + iac_args.removeprefix(" --parameter-overrides ") if iac_args else ""
            )
            steps.append(
                {
                    "name": f"Deploy CloudFormation {environment}",
                    "run": (
                        f"aws cloudformation deploy --region {plan.region} "
                        f"--stack-name {service_name}-{environment}-stack "
                        "--template-file template.yaml "
                        f"--capabilities CAPABILITY_NAMED_IAM{cfn_overrides}"
                    ),
                }
            )
        if bindings:
            steps.append(
                {
                    "name": "Wait for ECS services",
                    "run": "\n".join(_wait_commands(bindings, plan.region)),
                }
            )
        if has_lambda:
            steps.append(
                {
                    "name": "Smoke-check Lambda",
                    "run": (
                        f"aws lambda get-function --region {plan.region} "
                        f"--function-name {service_name}"
                    ),
                }
            )
        if has_static:
            steps.append(
                {
                    "name": "Sync static assets",
                    "run": "aws s3 sync ./dist s3://${{ vars.STATIC_BUCKET_NAME }} --delete",
                }
            )
        env_upper = environment.upper()
        if health_check_mode == "http":
            steps.append(
                {
                    "name": f"Verify {environment} health",
                    "env": {"HEALTH_URL": f"${{{{ vars.{env_upper}_HEALTH_URL }}}}"},
                    "run": (
                        'test -n "$HEALTH_URL" || '
                        f'{{ echo "{env_upper}_HEALTH_URL is required for HTTP health check"; '
                        "exit 1; }; "
                        "curl --fail --silent --show-error --retry 10 --retry-delay 15 "
                        '"$HEALTH_URL"'
                    ),
                }
            )
        if plan.deployment_manager is not None:
            rollback_alarms = [
                a.alarm_name for a in plan.deployment_manager.rollout_alarms if a.triggers_rollback
            ]
            if rollback_alarms:
                alarm_args = " ".join(rollback_alarms)
                steps.append(
                    {
                        "name": "Verify CloudWatch rollout alarms",
                        "run": (
                            f"FIRING=$(aws cloudwatch describe-alarms --region {plan.region} "
                            f"--alarm-names {alarm_args} --state-value ALARM "
                            "--query 'MetricAlarms[].AlarmName' --output text); "
                            'test -z "$FIRING" || '
                            '{ echo "Rollout alarm(s) firing: $FIRING"; exit 1; }'
                        ),
                    }
                )
        if bindings:
            prev_var = f"PREVIOUS_{env_upper}_IMAGE_DIGEST"
            rollback_iac_args = _iac_args(
                bindings, tool=iac_tool, tag="$PREVIOUS_IMAGE_DIGEST", use_digest=True
            )
            post_rollback_wait = " && ".join(_wait_commands(bindings, plan.region))
            post_rollback_health = (
                ' && test -n "$HEALTH_URL" && '
                'curl --fail --silent --show-error --retry 10 --retry-delay 15 "$HEALTH_URL"'
                if health_check_mode == "http"
                else ""
            )
            if iac_tool == "terraform":
                rollback_cmd = (
                    "terraform init && "
                    f"terraform workspace select -or-create {environment} && "
                    "terraform apply -auto-approve "
                    f'-var="deployment_environment={environment}"'
                    f"{rollback_iac_args} && {post_rollback_wait}{post_rollback_health}"
                )
            else:
                rollback_overrides = (
                    f" --parameter-overrides Environment={environment} "
                    + rollback_iac_args.removeprefix(" --parameter-overrides ")
                )
                rollback_cmd = (
                    f"aws cloudformation deploy --region {plan.region} "
                    f"--stack-name {service_name}-{environment}-stack "
                    "--template-file template.yaml --capabilities CAPABILITY_NAMED_IAM"
                    f"{rollback_overrides} && {post_rollback_wait}{post_rollback_health}"
                )
            rollback_env: dict[str, str] = {
                "PREVIOUS_IMAGE_DIGEST": f"${{{{ vars.{prev_var} }}}}",
            }
            if health_check_mode == "http":
                rollback_env["HEALTH_URL"] = f"${{{{ vars.{env_upper}_HEALTH_URL }}}}"
            steps.append(
                {
                    "name": f"Rollback {environment} on failure",
                    "if": "failure()",
                    "env": rollback_env,
                    "run": (
                        'test -n "$PREVIOUS_IMAGE_DIGEST" || '
                        f'{{ echo "{prev_var} is not configured"; exit 1; }}; ' + rollback_cmd
                    ),
                }
            )
        return steps

    test_job = {
        "runs-on": "ubuntu-latest",
        "steps": [
            {"name": "Checkout", "uses": "actions/checkout@v4"},
            {"name": "Run unit tests", "run": "echo 'Run project test suite here'"},
        ],
    }
    jobs: dict[str, object] = {"test": test_job}
    if include_staging and has_ecs:
        first_binding = next(iter(bindings.values()))
        jobs["build"] = {
            "needs": "test",
            "runs-on": "ubuntu-latest",
            "environment": "build",
            "permissions": {"id-token": "write", "contents": "read"},
            "outputs": {"image_digest": "${{ steps.publish-digest.outputs.image_digest }}"},
            "steps": [
                *oidc_steps("AWS_BUILD_ROLE_ARN"),
                *(
                    [{"uses": "docker/setup-qemu-action@v3"}]
                    if any(binding.architecture == "ARM64" for binding in bindings.values())
                    else []
                ),
                {"uses": "docker/setup-buildx-action@v3"},
                {
                    "name": "Login to Amazon ECR",
                    "id": "login-ecr",
                    "uses": "aws-actions/amazon-ecr-login@v2",
                },
                {
                    "name": "Build and push candidate",
                    "env": {"ECR_REGISTRY": "${{ steps.login-ecr.outputs.registry }}"},
                    "run": "\n".join(_build_commands(bindings, tag)),
                },
                {
                    "name": "Publish immutable image digest",
                    "id": "publish-digest",
                    "env": {
                        "ECR_REGISTRY": "${{ steps.login-ecr.outputs.registry }}",
                        "IMAGE_REPOSITORY": first_binding.repository,
                    },
                    "run": (
                        "DIGEST=$(aws ecr describe-images --repository-name "
                        '"$IMAGE_REPOSITORY" --image-ids imageTag=$GITHUB_SHA '
                        "--query 'imageDetails[0].imageDigest' --output text); "
                        'test -n "$DIGEST"; '
                        'echo "image_digest=$ECR_REGISTRY/$IMAGE_REPOSITORY@$DIGEST" '
                        '>> "$GITHUB_OUTPUT"'
                    ),
                },
            ],
        }
        promoted = "${{ needs.build.outputs.image_digest }}"
        jobs["deploy_staging"] = {
            "needs": ["test", "build"],
            "runs-on": "ubuntu-latest",
            "environment": "staging",
            "permissions": {"id-token": "write", "contents": "read"},
            "steps": environment_steps(
                "staging",
                promoted,
                use_digest=True,
                role_arn_key="AWS_STAGING_DEPLOY_ROLE_ARN",
            ),
        }
        production_needs: str | list[str] = ["test", "build", "deploy_staging"]
        production_image_ref = "${{ needs.build.outputs.image_digest }}"
        production_use_digest = True
    else:
        production_needs = "test"
        production_image_ref = tag
        production_use_digest = False
    jobs["deploy"] = {
        "needs": production_needs,
        "runs-on": "ubuntu-latest",
        "environment": "production",
        "permissions": {"id-token": "write", "contents": "read"},
        "steps": environment_steps(
            "production",
            production_image_ref,
            use_digest=production_use_digest,
            role_arn_key="AWS_DEPLOY_ROLE_ARN",
        ),
    }
    return yaml.safe_dump(
        {
            "name": f"CloudPilot Deploy ({service_name})",
            "on": {"push": {"branches": [default_branch]}, "workflow_dispatch": {}},
            "concurrency": {
                "group": f"cloudpilot-deploy-{service_name}-${{{{ github.ref }}}}",
                "cancel-in-progress": False,
            },
            "permissions": {"contents": "read"},
            "jobs": jobs,
        },
        sort_keys=False,
    )


def generate_jenkinsfile(
    plan: ArchitecturePlan,
    *,
    service_name: str = "cloudpilot-app",
    iac_tool: Literal["terraform", "cloudformation"] = "terraform",
) -> str:
    """Generate a declarative Jenkinsfile with Docker/ECR build and manual approval stage."""
    _validated_workflow_inputs(service_name, plan.region)
    has_ecs, _, _ = _plan_flags(plan)
    bindings = ecs_bindings(plan)
    tag = "$BUILD_NUMBER"
    iac_args = _iac_args(bindings, tool=iac_tool, tag=tag)
    builds = "\n                    ".join(_build_commands(bindings, tag))
    docker_stage = ""
    if has_ecs:
        docker_stage = f"""
        stage('Build & Push Docker Image') {{
            steps {{
                sh '''
                    aws ecr get-login-password --region {plan.region} \\
                      | docker login --username AWS --password-stdin $ECR_REGISTRY
                    {builds}
                '''
            }}
        }}"""

    deploy_cmd = (
        f"terraform init && terraform plan -out=tfplan{iac_args} "
        "&& terraform apply -auto-approve tfplan"
        if iac_tool == "terraform"
        else (
            f"aws cloudformation deploy --region {plan.region} "
            f"--stack-name {service_name}-stack --template-file template.yaml "
            f"--capabilities CAPABILITY_NAMED_IAM{iac_args}"
        )
    )
    if bindings:
        deploy_cmd += " && " + " && ".join(_wait_commands(bindings, plan.region))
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
    _validated_workflow_inputs(service_name, plan.region)
    has_ecs, _, _ = _plan_flags(plan)
    bindings = ecs_bindings(plan)
    tag = "$CI_COMMIT_SHA"
    iac_args = _iac_args(bindings, tool=iac_tool, tag=tag)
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
            "script": _build_commands(bindings, tag),
        }
    deploy_script = (
        [
            "terraform init",
            f"terraform plan -out=tfplan{iac_args}",
            "terraform apply -auto-approve tfplan",
        ]
        if iac_tool == "terraform"
        else [
            f"aws cloudformation deploy --region {plan.region} "
            f"--stack-name {service_name}-stack --template-file template.yaml "
            f"--capabilities CAPABILITY_NAMED_IAM{iac_args}"
        ]
    )
    doc["deploy_production"] = {
        "stage": "deploy_aws",
        "image": "amazon/aws-cli:latest",
        "when": "manual",
        "environment": {"name": "production"},
        "script": [*deploy_script, *_wait_commands(bindings, plan.region)],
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


def _validate_oidc(parsed: dict[Any, Any], issues: list[str]) -> None:
    events = parsed.get("on", parsed.get(True))
    if not isinstance(events, dict) or not events or set(events) - {"push", "workflow_dispatch"}:
        issues.append("Production workflow triggers must be restricted to push or manual dispatch.")
    if parsed.get("permissions") != {"contents": "read"}:
        issues.append("Workflow permission must be limited to contents: read.")
    jobs = parsed.get("jobs")
    if not isinstance(jobs, dict):
        issues.append("GitHub jobs must be a mapping.")
        return
    for name, job in jobs.items():
        if not isinstance(job, dict):
            issues.append("GitHub job must be a mapping.")
            continue
        if name not in {"build", "deploy", "deploy_staging"} and job.get("permissions", {}) not in (
            {},
            {"contents": "read"},
        ):
            issues.append("Only the deployment job may request an OIDC token.")
        if name not in {"build", "deploy", "deploy_staging"}:
            continue
        if job.get("permissions") != {"contents": "read", "id-token": "write"}:
            issues.append("Deployment environments must be limited to checkout and OIDC.")
        if name == "deploy" and job.get("environment") != "production":
            issues.append("Deployment requires the production environment.")
        if name == "deploy" and job.get("needs") not in (
            "test",
            ["test", "staging"],
            ["test", "build", "deploy_staging"],
        ):
            issues.append("Deployment requires the test job and, when configured, staging.")
        if name == "deploy_staging" and job.get("environment") != "staging":
            issues.append("Staging requires the staging environment.")
        if name == "deploy_staging" and job.get("needs") != ["test", "build"]:
            issues.append("Staging requires the test and build jobs.")
        if name == "build" and job.get("environment") != "build":
            issues.append("Build requires the build environment.")
        if name == "build" and job.get("needs") != "test":
            issues.append("Build requires the test job.")
        expected_role = {
            "build": "${{ secrets.AWS_BUILD_ROLE_ARN }}",
            "deploy_staging": "${{ secrets.AWS_STAGING_DEPLOY_ROLE_ARN }}",
            "deploy": "${{ secrets.AWS_DEPLOY_ROLE_ARN }}",
        }[name]
        steps = job.get("steps")
        if not isinstance(steps, list):
            issues.append("Deployment steps must be a list.")
            continue
        oidc = 0
        for step in steps:
            if not isinstance(step, dict):
                issues.append("GitHub step must be a mapping.")
                continue
            if str(step.get("uses", "")).startswith("aws-actions/configure-aws-credentials@"):
                oidc += 1
                kwargs = step.get("with")
                if (
                    not isinstance(kwargs, dict)
                    or set(kwargs) != {"role-to-assume", "aws-region", "role-duration-seconds"}
                    or kwargs["role-to-assume"] != expected_role
                    or kwargs["role-duration-seconds"] != 900
                ):
                    issues.append("AWS credentials step must use short-lived OIDC role assumption.")
        if oidc != 1:
            issues.append("Deployment must configure exactly one OIDC credential step.")
    if "deploy" not in jobs:
        issues.append("GitHub workflow is missing its deployment job.")


def _validate_trust(policy: dict[str, Any], expected_subject: str, issues: list[str]) -> None:
    statements = policy.get("Statement")
    if not isinstance(statements, list) or len(statements) != 1:
        issues.append("Deploy role must have one narrowly scoped GitHub OIDC trust statement.")
        return
    statement = statements[0]
    if not isinstance(statement, dict):
        issues.append("Invalid IAM trust statement.")
        return
    principal = statement.get("Principal")
    federated = principal.get("Federated", "") if isinstance(principal, dict) else ""
    conditions = {
        "StringEquals": {
            "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
            "token.actions.githubusercontent.com:sub": expected_subject,
        }
    }
    if (
        not re.fullmatch(
            r"repo:[\w.-]+/[\w.-]+:environment:(?:build|staging|production)", expected_subject
        )
        or statement.get("Effect") != "Allow"
        or statement.get("Action") != "sts:AssumeRoleWithWebIdentity"
        or not isinstance(federated, str)
        or not re.fullmatch(
            r"arn:aws:iam::[0-9]{12}:oidc-provider/token.actions.githubusercontent.com", federated
        )
        or not isinstance(principal, dict)
        or set(principal) != {"Federated"}
        or statement.get("Condition") != conditions
    ):
        issues.append("IAM OIDC trust must pin the GitHub production subject and STS audience.")


def _validate_role_permissions(
    policy: dict[str, Any],
    allowed: dict[str, frozenset[str]],
    issues: list[str],
) -> None:
    statements = policy.get("Statement")
    if not isinstance(statements, list) or not statements:
        issues.append("Deployment IAM permission statements must be provided.")
        return
    for statement in statements:
        if not isinstance(statement, dict):
            issues.append("Invalid IAM permission statement.")
            continue
        if statement.get("Effect") == "Deny":
            continue
        actions = statement.get("Action")
        resources = statement.get("Resource")
        actions = [actions] if isinstance(actions, str) else actions
        resources = [resources] if isinstance(resources, str) else resources
        if (
            statement.get("Effect") != "Allow"
            or "NotAction" in statement
            or "NotResource" in statement
            or not isinstance(actions, list)
            or not actions
            or not isinstance(resources, list)
            or not resources
        ):
            issues.append("IAM allow statements must enumerate actions and resources.")
            continue
        for action in actions:
            for resource in resources:
                if (
                    not isinstance(action, str)
                    or not isinstance(resource, str)
                    or any(ch in action for ch in "*?")
                    or (
                        any(ch in resource for ch in "*?")
                        and not (resource == "*" and action == "ecr:GetAuthorizationToken")
                    )
                    or resource not in allowed.get(action, frozenset())
                ):
                    issues.append("Deployment role exceeds the approved IAM action/resource scope.")


def validate_cicd_artifact(
    target: CicdTarget,
    content: str,
    *,
    iam_trust: dict[str, Any] | None = None,
    expected_subject: str | None = None,
    iam_permissions: dict[str, Any] | None = None,
    allowed_iam_resources: dict[str, frozenset[str]] | None = None,
) -> CicdValidationResult:
    """Validate CI/CD syntax, approval gates, non-root Docker safety, and zero secret leaks."""
    issues: list[str] = []
    if _SECRET_LEAK_RE.search(content) or re.search(
        r"(?i)\b(?:aws[_-](?:access[_-]key[_-]id|secret[_-]access[_-]key)|"
        r"administratoraccess|write-all)\b",
        content,
    ):
        issues.append("Hardcoded secret pattern detected in CI/CD artifact.")

    if target in {"github_actions", "gitlab_ci"}:
        try:
            parsed = yaml.safe_load(content)
            if not isinstance(parsed, dict):
                issues.append("YAML root must be a mapping.")
            elif target == "github_actions" and "jobs" not in parsed:
                issues.append("GitHub Actions workflow missing 'jobs' section.")
            elif target == "github_actions":
                _validate_oidc(parsed, issues)
                if iam_trust is not None or expected_subject is not None:
                    _validate_trust(iam_trust or {}, expected_subject or "", issues)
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

    if iam_permissions is not None or allowed_iam_resources is not None:
        _validate_role_permissions(iam_permissions or {}, allowed_iam_resources or {}, issues)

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
