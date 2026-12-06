"""Phase 4: CloudFormation / AWS SAM YAML generator, structural validator, and deploy CLI helper."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from typing import Any, Literal

import yaml
from pydantic import Field

from cloudpilot_ai.contracts import ArchitecturePlan, Component, ComponentType, Strict


class TemplateValidationIssue(Strict):
    severity: Literal["ERROR", "WARNING"]
    code: str
    resource_id: str | None = None
    message: str


class TemplateValidationResult(Strict):
    valid: bool
    format: Literal["cloudformation", "sam"]
    issues: list[TemplateValidationIssue] = Field(default_factory=list)
    cfn_lint_ran: bool = False


class DeploymentArtifact(Strict):
    format: Literal["cloudformation", "sam"]
    stack_name: str
    region: str
    template_yaml: str
    validation: TemplateValidationResult
    deploy_commands: list[str]


def _pascal_id(component_id: str) -> str:
    parts = [p for p in re.split(r"[^a-zA-Z0-9]+", component_id) if p]
    raw = "".join(p[:1].upper() + p[1:] for p in parts) or "Resource"
    return raw if raw[0].isalpha() else f"Res{raw}"


class _CFNTag:
    def __init__(self, tag: str, value: Any) -> None:
        self.tag = tag
        self.value = value


def _cfn_representer(tag_name: str):
    def _rep(dumper: yaml.SafeDumper, data: _CFNTag) -> yaml.Node:
        if isinstance(data.value, list):
            return dumper.represent_sequence(tag_name, data.value)
        return dumper.represent_scalar(tag_name, str(data.value))

    return _rep


class _CFNDumper(yaml.SafeDumper):
    pass


for _tag in ("!Ref", "!GetAtt", "!Sub"):
    _CFNDumper.add_representer(_CFNTag, lambda d, data: _cfn_representer(data.tag)(d, data))


class _CFNLoader(yaml.SafeLoader):
    pass


def _construct_cfn_tag(loader: yaml.SafeLoader, tag_suffix: str, node: yaml.Node) -> dict[str, Any]:
    if isinstance(node, yaml.ScalarNode):
        return {f"Fn::{tag_suffix}": loader.construct_scalar(node)}
    if isinstance(node, yaml.SequenceNode):
        return {f"Fn::{tag_suffix}": loader.construct_sequence(node)}
    return {f"Fn::{tag_suffix}": loader.construct_mapping(node)}


_CFNLoader.add_multi_constructor("!", _construct_cfn_tag)


def _component_to_cfn_resources(
    comp: Component,
    logical_map: dict[str, str],
    *,
    use_sam: bool,
) -> dict[str, dict[str, Any]]:
    lid = logical_map[comp.id]
    deps = [logical_map[d] for d in comp.depends_on if d in logical_map]
    base_kwargs: dict[str, Any] = {"DependsOn": deps} if deps else {}

    if comp.type == ComponentType.VPC:
        cidr = str(comp.config.get("cidr") or "10.42.0.0/16")
        return {
            lid: {
                "Type": "AWS::EC2::VPC",
                "Properties": {
                    "CidrBlock": cidr,
                    "EnableDnsHostnames": True,
                    "EnableDnsSupport": True,
                    "Tags": [{"Key": "Name", "Value": f"{comp.id}-vpc"}],
                },
            }
        }

    if comp.type == ComponentType.ALB:
        return {
            lid: {
                "Type": "AWS::ElasticLoadBalancingV2::LoadBalancer",
                **base_kwargs,
                "Properties": {
                    "Scheme": str(comp.config.get("scheme") or "internet-facing"),
                    "Type": "application",
                    "IpAddressType": "ipv4",
                },
            }
        }

    if comp.type == ComponentType.ECS_SERVICE:
        port = int(comp.config.get("port") or 8000)
        cpu = str(comp.config.get("cpu") or 256)
        mem = str(comp.config.get("memory") or 512)
        count = int(comp.config.get("desired_count") or 1)
        cluster_id = f"{lid}Cluster"
        td_id = f"{lid}TaskDef"
        return {
            cluster_id: {
                "Type": "AWS::ECS::Cluster",
                "Properties": {"ClusterName": f"{comp.id}-cluster"},
            },
            td_id: {
                "Type": "AWS::ECS::TaskDefinition",
                "Properties": {
                    "Family": comp.id,
                    "NetworkMode": "awsvpc",
                    "RequiresCompatibilities": ["FARGATE"],
                    "Cpu": cpu,
                    "Memory": mem,
                    "ContainerDefinitions": [
                        {
                            "Name": comp.id,
                            "Image": _CFNTag(
                                "!Sub",
                                "${AWS::AccountId}.dkr.ecr.${AWS::Region}.amazonaws.com/"
                                + f"{comp.id}:latest",
                            ),
                            "PortMappings": [{"ContainerPort": port, "Protocol": "tcp"}],
                        }
                    ],
                },
            },
            lid: {
                "Type": "AWS::ECS::Service",
                "DependsOn": [*deps, cluster_id, td_id],
                "Properties": {
                    "Cluster": _CFNTag("!Ref", cluster_id),
                    "TaskDefinition": _CFNTag("!Ref", td_id),
                    "DesiredCount": count,
                    "LaunchType": "FARGATE",
                },
            },
        }

    if comp.type == ComponentType.RDS:
        engine = str(comp.config.get("engine") or "postgres")
        if "aurora" in engine.lower():
            return {
                lid: {
                    "Type": "AWS::RDS::DBCluster",
                    **base_kwargs,
                    "Properties": {
                        "Engine": "aurora-postgresql",
                        "MasterUsername": "cloudpilot",
                        "MasterUserPassword": _CFNTag("!Ref", "DBMasterPassword"),
                        "StorageEncrypted": True,
                    },
                }
            }
        return {
            lid: {
                "Type": "AWS::RDS::DBInstance",
                **base_kwargs,
                "Properties": {
                    "Engine": "postgres" if engine == "postgresql" else engine,
                    "DBInstanceClass": str(comp.config.get("instance_class") or "db.t4g.micro"),
                    "AllocatedStorage": str(comp.config.get("storage_gb") or 20),
                    "MasterUsername": "cloudpilot",
                    "MasterUserPassword": _CFNTag("!Ref", "DBMasterPassword"),
                    "StorageEncrypted": True,
                },
            }
        }

    if comp.type == ComponentType.ELASTICACHE:
        return {
            lid: {
                "Type": "AWS::ElastiCache::CacheCluster",
                **base_kwargs,
                "Properties": {
                    "Engine": "redis",
                    "CacheNodeType": str(comp.config.get("node_type") or "cache.t4g.micro"),
                    "NumCacheNodes": 1,
                },
            }
        }

    if comp.type == ComponentType.LAMBDA:
        if use_sam:
            return {
                lid: {
                    "Type": "AWS::Serverless::Function",
                    **base_kwargs,
                    "Properties": {
                        "Runtime": str(comp.config.get("runtime") or "python3.12"),
                        "Handler": "app.handler",
                        "CodeUri": "./src",
                        "MemorySize": int(comp.config.get("memory_mb") or 512),
                    },
                }
            }
        return {
            lid: {
                "Type": "AWS::Lambda::Function",
                **base_kwargs,
                "Properties": {
                    "Runtime": str(comp.config.get("runtime") or "python3.12"),
                    "Handler": "app.handler",
                    "Role": _CFNTag("!Ref", "LambdaExecutionRoleArn"),
                    "MemorySize": int(comp.config.get("memory_mb") or 512),
                    "Code": {"ZipFile": "def handler(event, context): return {'statusCode': 200}"},
                },
            }
        }

    if comp.type == ComponentType.S3:
        return {
            lid: {
                "Type": "AWS::S3::Bucket",
                **base_kwargs,
                "Properties": {
                    "PublicAccessBlockConfiguration": {
                        "BlockPublicAcls": True,
                        "BlockPublicPolicy": True,
                        "IgnorePublicAcls": True,
                        "RestrictPublicBuckets": True,
                    }
                },
            }
        }

    if comp.type == ComponentType.CLOUDFRONT:
        return {
            lid: {
                "Type": "AWS::CloudFront::Distribution",
                **base_kwargs,
                "Properties": {
                    "DistributionConfig": {
                        "Enabled": True,
                        "DefaultCacheBehavior": {
                            "TargetOriginId": "DefaultOrigin",
                            "ViewerProtocolPolicy": "redirect-to-https",
                            "ForwardedValues": {"QueryString": False},
                        },
                    }
                },
            }
        }

    if comp.type == ComponentType.ECR:
        return {
            lid: {
                "Type": "AWS::ECR::Repository",
                **base_kwargs,
                "Properties": {"ImageScanningConfiguration": {"ScanOnPush": True}},
            }
        }

    if comp.type == ComponentType.SECRETS_MANAGER:
        return {
            lid: {
                "Type": "AWS::SecretsManager::Secret",
                **base_kwargs,
                "Properties": {"Name": f"cloudpilot/{comp.id}"},
            }
        }

    if comp.type == ComponentType.CLOUDWATCH:
        return {
            lid: {
                "Type": "AWS::Logs::LogGroup",
                **base_kwargs,
                "Properties": {"RetentionInDays": int(comp.config.get("retention_days") or 14)},
            }
        }

    if comp.type == ComponentType.SQS:
        return {
            lid: {
                "Type": "AWS::SQS::Queue",
                **base_kwargs,
                "Properties": {
                    "VisibilityTimeout": int(comp.config.get("visibility_timeout_sec") or 30)
                },
            }
        }

    # ComponentType.OTHER (e.g., EC2 instance) or Route53
    if comp.type == ComponentType.ROUTE53:
        return {
            lid: {
                "Type": "AWS::Route53::HostedZone",
                **base_kwargs,
                "Properties": {"Name": str(comp.config.get("domain") or "example.internal")},
            }
        }

    return {
        lid: {
            "Type": "AWS::EC2::Instance",
            **base_kwargs,
            "Properties": {
                "InstanceType": str(comp.config.get("instance_type") or "t4g.micro"),
                "ImageId": _CFNTag("!Ref", "AmiId"),
            },
        }
    }


def generate_cfn_template(plan: ArchitecturePlan, *, use_sam: bool = False) -> str:
    """Convert an ArchitecturePlan into a CloudFormation or AWS SAM YAML template."""
    logical_map = {c.id: _pascal_id(c.id) for c in plan.components}
    parameters: dict[str, Any] = {}
    resources: dict[str, dict[str, Any]] = {}
    outputs: dict[str, dict[str, Any]] = {}

    if any(c.type == ComponentType.RDS for c in plan.components):
        parameters["DBMasterPassword"] = {
            "Type": "String",
            "NoEcho": True,
            "MinLength": 8,
            "Description": "Master password for RDS/Aurora (injected at deploy time).",
        }
    if not use_sam and any(c.type == ComponentType.LAMBDA for c in plan.components):
        parameters["LambdaExecutionRoleArn"] = {
            "Type": "String",
            "Description": "IAM execution role ARN for Lambda function.",
        }
    if any(c.type == ComponentType.OTHER for c in plan.components):
        parameters["AmiId"] = {
            "Type": "AWS::SSM::Parameter::Value<AWS::EC2::Image::Id>",
            "Default": "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64",
        }

    for comp in plan.components:
        resources.update(_component_to_cfn_resources(comp, logical_map, use_sam=use_sam))
        lid = logical_map[comp.id]
        outputs[f"{lid}Ref"] = {
            "Description": f"Logical reference for {comp.id}",
            "Value": _CFNTag("!Ref", lid),
        }

    doc: dict[str, Any] = {
        "AWSTemplateFormatVersion": "2010-09-09",
        "Description": f"CloudPilot generated stack for region {plan.region}",
    }
    if use_sam:
        doc["Transform"] = "AWS::Serverless-2016-10-31"
    if parameters:
        doc["Parameters"] = parameters
    doc["Resources"] = resources
    doc["Outputs"] = outputs

    return yaml.dump(doc, Dumper=_CFNDumper, sort_keys=False, default_flow_style=False)


def validate_cfn_template(template_yaml: str) -> TemplateValidationResult:
    """Validate CloudFormation/SAM YAML structure, DependsOn DAG, and optional cfn-lint."""
    issues: list[TemplateValidationIssue] = []
    try:
        doc = yaml.load(template_yaml, Loader=_CFNLoader)  # noqa: S506 - SafeLoader subclass
    except yaml.YAMLError as exc:
        return TemplateValidationResult(
            valid=False,
            format="cloudformation",
            issues=[
                TemplateValidationIssue(
                    severity="ERROR",
                    code="YAML_PARSE_ERROR",
                    message=f"Invalid YAML syntax: {exc}",
                )
            ],
        )

    if not isinstance(doc, dict):
        return TemplateValidationResult(
            valid=False,
            format="cloudformation",
            issues=[
                TemplateValidationIssue(
                    severity="ERROR",
                    code="INVALID_ROOT",
                    message="Template root must be a YAML mapping.",
                )
            ],
        )

    fmt: Literal["cloudformation", "sam"] = (
        "sam" if doc.get("Transform") == "AWS::Serverless-2016-10-31" else "cloudformation"
    )
    if str(doc.get("AWSTemplateFormatVersion", "")) != "2010-09-09":
        issues.append(
            TemplateValidationIssue(
                severity="ERROR",
                code="MISSING_FORMAT_VERSION",
                message="AWSTemplateFormatVersion must be '2010-09-09'.",
            )
        )

    resources = doc.get("Resources")
    if not isinstance(resources, dict) or not resources:
        issues.append(
            TemplateValidationIssue(
                severity="ERROR",
                code="EMPTY_RESOURCES",
                message="Resources mapping must be non-empty.",
            )
        )
        return TemplateValidationResult(valid=False, format=fmt, issues=issues)

    known_resources = set(resources.keys())
    adj: dict[str, list[str]] = {rid: [] for rid in known_resources}
    for rid, body in resources.items():
        if not isinstance(body, dict) or not str(body.get("Type", "")).startswith("AWS::"):
            issues.append(
                TemplateValidationIssue(
                    severity="ERROR",
                    code="INVALID_RESOURCE_TYPE",
                    resource_id=rid,
                    message=f"Resource {rid} must declare an AWS::* Type.",
                )
            )
            continue
        deps = body.get("DependsOn", [])
        if isinstance(deps, str):
            deps = [deps]
        if isinstance(deps, list):
            for dep in deps:
                if dep not in known_resources:
                    issues.append(
                        TemplateValidationIssue(
                            severity="ERROR",
                            code="DANGLING_DEPENDS_ON",
                            resource_id=rid,
                            message=f"Resource {rid} DependsOn unknown resource {dep}.",
                        )
                    )
                else:
                    adj[rid].append(dep)

    # Cycle detection in DependsOn
    visiting: set[str] = set()
    visited: set[str] = set()

    def _has_cycle(node: str) -> bool:
        if node in visiting:
            return True
        if node in visited:
            return False
        visiting.add(node)
        for nxt in adj.get(node, []):
            if _has_cycle(nxt):
                return True
        visiting.remove(node)
        visited.add(node)
        return False

    for rid in known_resources:
        if _has_cycle(rid):
            issues.append(
                TemplateValidationIssue(
                    severity="ERROR",
                    code="CYCLIC_DEPENDS_ON",
                    resource_id=rid,
                    message=f"Cycle detected in DependsOn involving {rid}.",
                )
            )
            break

    cfn_lint_ran = False
    cfn_lint_bin = shutil.which("cfn-lint")
    if cfn_lint_bin:
        cfn_lint_ran = True
        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=True) as tmp:
            tmp.write(template_yaml)
            tmp.flush()
            proc = subprocess.run(  # noqa: S603 - fixed binary path + temp YAML file
                [cfn_lint_bin, "--format", "parseable", tmp.name],
                capture_output=True,
                text=True,
                timeout=20,
            )
            for line in proc.stdout.splitlines():
                if ":E" in line:
                    issues.append(
                        TemplateValidationIssue(
                            severity="ERROR",
                            code="CFN_LINT_ERROR",
                            message=line[:300],
                        )
                    )

    valid = not any(i.severity == "ERROR" for i in issues)
    return TemplateValidationResult(
        valid=valid,
        format=fmt,
        issues=issues,
        cfn_lint_ran=cfn_lint_ran,
    )


def build_deployment_artifact(
    plan: ArchitecturePlan,
    *,
    stack_name: str = "cloudpilot-app",
    use_sam: bool = False,
) -> DeploymentArtifact:
    """Generate and validate CloudFormation/SAM YAML plus exact non-executing deploy commands."""
    template_yaml = generate_cfn_template(plan, use_sam=use_sam)
    validation = validate_cfn_template(template_yaml)
    template_file = "template.yaml" if use_sam else "cloudformation.yaml"
    if use_sam:
        cmds = [
            f"sam validate --template-file {template_file} --region {plan.region}",
            (
                f"sam deploy --template-file {template_file} --stack-name {stack_name} "
                f"--region {plan.region} --capabilities CAPABILITY_IAM"
            ),
        ]
    else:
        cmds = [
            (
                f"aws cloudformation validate-template --template-body file://{template_file} "
                f"--region {plan.region}"
            ),
            (
                f"aws cloudformation deploy --template-file {template_file} "
                f"--stack-name {stack_name} --region {plan.region} --capabilities CAPABILITY_IAM"
            ),
        ]
    return DeploymentArtifact(
        format=validation.format,
        stack_name=stack_name,
        region=plan.region,
        template_yaml=template_yaml,
        validation=validation,
        deploy_commands=cmds,
    )
