"""Terraform/OpenTofu code of an environment, for people: readable, complete and tested against what
CloudPilot applies (ADR-096)."""

from cloudpilot_ai.deployment.terraform.design import input_of_design
from cloudpilot_ai.deployment.terraform.project import VALUES, write_project

__all__ = ["VALUES", "input_of_design", "write_project"]
