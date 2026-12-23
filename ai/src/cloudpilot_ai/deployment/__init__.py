"""Phase 4 deployment artifact generation & validation (CFN, SAM, Terraform, Ansible)."""

from cloudpilot_ai.deployment.ansible_generator import (
    build_ansible_artifact,
    generate_ansible_playbook,
    validate_ansible_playbook,
)
from cloudpilot_ai.deployment.cfn_generator import (
    DeploymentArtifact,
    TemplateValidationIssue,
    TemplateValidationResult,
    build_deployment_artifact,
    generate_cfn_template,
    validate_cfn_template,
)
from cloudpilot_ai.deployment.cicd_generator import (
    CicdArtifact,
    CicdValidationResult,
    build_cicd_artifact,
    generate_github_actions,
    generate_gitlab_ci,
    generate_jenkinsfile,
    validate_cicd_artifact,
)
from cloudpilot_ai.deployment.stack_export import build_stack_artifact
from cloudpilot_ai.deployment.tf_generator import (
    build_terraform_artifact,
    generate_tf_template,
    validate_tf_template,
)

__all__ = [
    "CicdArtifact",
    "CicdValidationResult",
    "DeploymentArtifact",
    "TemplateValidationIssue",
    "TemplateValidationResult",
    "build_ansible_artifact",
    "build_cicd_artifact",
    "build_deployment_artifact",
    "build_stack_artifact",
    "build_terraform_artifact",
    "generate_ansible_playbook",
    "generate_cfn_template",
    "generate_github_actions",
    "generate_gitlab_ci",
    "generate_jenkinsfile",
    "generate_tf_template",
    "validate_ansible_playbook",
    "validate_cfn_template",
    "validate_cicd_artifact",
    "validate_tf_template",
]
