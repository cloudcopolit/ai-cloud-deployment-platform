"""AWS CDK and Pulumi deterministic metadata & synthesized template parsers."""

from __future__ import annotations

import json
import re

import yaml

from cloudpilot_ai.models.cir import IaCResource
from cloudpilot_ai.parsers.cloudformation import parse_cloudformation_file

_CDK_CONSTRUCT_RE = re.compile(
    r"""new\s+(?:[a-zA-Z_]\w*\.)?(Vpc|SecurityGroup|Cluster|FargateService|ApplicationLoadBalancedFargateService|DatabaseInstance|Bucket|Function|Role)\s*\("""
)


def parse_cdk_or_pulumi(path: str, text: str) -> list[IaCResource]:
    """Parse cdk.json, cdk.out/*.template.json, CDK source constructs, or Pulumi.yaml."""
    lower = path.lower()
    name = path.rsplit("/", 1)[-1].lower()
    if lower.endswith(".template.json"):
        out = parse_cloudformation_file(path, text)
        return [r.model_copy(update={"iac_source": "cdk"}) for r in out]
    if name == "cdk.json":
        try:
            data = json.loads(text)
        except ValueError:
            return []
        if not isinstance(data, dict):
            return []
        return [
            IaCResource(
                id=f"cdk:App/{path}",
                provider="aws",
                iac_source="cdk",
                resource_type="CDKApp",
                logical_name="cdk-app",
                file_path=path,
                attributes={
                    "app": data.get("app"),
                    "context_keys": sorted((data.get("context") or {}).keys()),
                },
            )
        ]
    if name in {"pulumi.yaml", "pulumi.yml"}:
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError:
            return []
        if not isinstance(data, dict):
            return []
        return [
            IaCResource(
                id=f"pulumi:Project/{data.get('name', 'app')}",
                provider="other",
                iac_source="cloudformation",
                resource_type="PulumiProject",
                logical_name=str(data.get("name") or "pulumi"),
                file_path=path,
                attributes={"runtime": data.get("runtime")},
            )
        ]
    if lower.endswith((".ts", ".py")) and ("aws-cdk" in text or "aws_cdk" in text):
        constructs = sorted(set(_CDK_CONSTRUCT_RE.findall(text)))
        return [
            IaCResource(
                id=f"cdk:{c}/{path}",
                provider="aws",
                iac_source="cdk",
                resource_type=f"CDK::{c}",
                logical_name=c,
                file_path=path,
                attributes={"construct": c},
            )
            for c in constructs
        ]
    return []
