"""AWS-first capability registry and deterministic static rules."""

from cloudpilot_ai.aws.registry import (
    AWSServiceCapability,
    AWSServiceCapabilityRegistry,
    default_aws_registry,
)
from cloudpilot_ai.aws.rules import evaluate_aws_rules

__all__ = [
    "AWSServiceCapability",
    "AWSServiceCapabilityRegistry",
    "default_aws_registry",
    "evaluate_aws_rules",
]
