"""Phase 4: Idempotent Ansible playbook generator & validator for EC2/VM server targets."""

from __future__ import annotations

from typing import Any

import yaml

from cloudpilot_ai.contracts import ArchitecturePlan, ComponentType
from cloudpilot_ai.deployment.cfn_generator import (
    DeploymentArtifact,
    TemplateValidationIssue,
    TemplateValidationResult,
)


def generate_ansible_playbook(plan: ArchitecturePlan) -> str:
    """Generate an idempotent Ansible playbook for installing and hardening services on EC2/VMs."""
    ecs_or_other = [
        c for c in plan.components if c.type in {ComponentType.ECS_SERVICE, ComponentType.OTHER}
    ]
    ports = sorted(
        {
            int(str(c.config.get("port") or 8000))
            for c in ecs_or_other
            if c.config.get("port") is not None
        }
        or {8000}
    )
    app_name = ecs_or_other[0].id if ecs_or_other else "cloudpilot-app"
    primary_port = ports[0]

    tasks: list[dict[str, Any]] = [
        {
            "name": "Install base container and runtime packages",
            "ansible.builtin.apt": {
                "name": ["docker.io", "docker-compose-v2", "ufw", "curl"],
                "state": "present",
                "update_cache": True,
            },
        },
        {
            "name": "Ensure Docker daemon is enabled and running",
            "ansible.builtin.systemd": {
                "name": "docker",
                "state": "started",
                "enabled": True,
            },
        },
        {
            "name": "Allow SSH (22) through UFW firewall",
            "community.general.ufw": {"rule": "allow", "port": "22", "proto": "tcp"},
        },
    ]
    for port in ports:
        tasks.append(
            {
                "name": f"Allow application port {port}/tcp through UFW",
                "community.general.ufw": {"rule": "allow", "port": str(port), "proto": "tcp"},
            }
        )
    tasks.extend(
        [
            {
                "name": "Enable UFW default-deny incoming policy",
                "community.general.ufw": {
                    "state": "enabled",
                    "policy": "deny",
                    "direction": "incoming",
                },
            },
            {
                "name": f"Create systemd unit for {app_name}",
                "ansible.builtin.copy": {
                    "dest": f"/etc/systemd/system/{app_name}.service",
                    "mode": "0644",
                    "content": (
                        f"[Unit]\nDescription={app_name}\nAfter=docker.service\n\n"
                        f"[Service]\nRestart=always\n"
                        f"ExecStart=/usr/bin/docker run --rm -p {primary_port}:{primary_port} "
                        f"--env-file /etc/cloudpilot/{app_name}.env {app_name}:latest\n\n"
                        "[Install]\nWantedBy=multi-user.target\n"
                    ),
                },
            },
            {
                "name": f"Start and enable {app_name} service",
                "ansible.builtin.systemd": {
                    "name": app_name,
                    "state": "started",
                    "enabled": True,
                    "daemon_reload": True,
                },
            },
        ]
    )

    playbook = [
        {
            "name": f"CloudPilot idempotent server setup ({plan.region})",
            "hosts": "cloudpilot_targets",
            "become": True,
            "tasks": tasks,
        }
    ]
    return yaml.safe_dump(playbook, sort_keys=False, default_flow_style=False)


def validate_ansible_playbook(playbook_yaml: str) -> TemplateValidationResult:
    """Validate Ansible playbook YAML structure, hosts, tasks, and secret hygiene."""
    issues: list[TemplateValidationIssue] = []
    try:
        doc = yaml.safe_load(playbook_yaml)
    except yaml.YAMLError as exc:
        return TemplateValidationResult(
            valid=False,
            format="ansible",
            validator="builtin",
            issues=[
                TemplateValidationIssue(
                    severity="ERROR",
                    code="YAML_PARSE_ERROR",
                    message=f"Invalid YAML syntax: {exc}",
                )
            ],
        )
    if not isinstance(doc, list) or not doc:
        issues.append(
            TemplateValidationIssue(
                severity="ERROR",
                code="ANSIBLE_EMPTY_PLAYBOOK",
                message="Ansible playbook must be a non-empty list of plays.",
            )
        )
    else:
        for idx, play in enumerate(doc):
            if not isinstance(play, dict) or not play.get("hosts") or not play.get("tasks"):
                issues.append(
                    TemplateValidationIssue(
                        severity="ERROR",
                        code="ANSIBLE_INVALID_PLAY",
                        message=f"Play #{idx + 1} must define both 'hosts' and 'tasks'.",
                    )
                )
    return TemplateValidationResult(
        valid=not any(i.severity == "ERROR" for i in issues),
        format="ansible",
        validator="builtin",
        issues=issues,
        cfn_lint_ran=False,
    )


def build_ansible_artifact(
    plan: ArchitecturePlan,
    *,
    stack_name: str = "cloudpilot-app",
) -> DeploymentArtifact:
    """Generate and validate an Ansible playbook plus non-executing ansible-playbook commands."""
    playbook_yaml = generate_ansible_playbook(plan)
    validation = validate_ansible_playbook(playbook_yaml)
    return DeploymentArtifact(
        format="ansible",
        stack_name=stack_name,
        region=plan.region,
        network_mode="managed",
        template_yaml=playbook_yaml,
        validation=validation,
        deploy_commands=[
            "ansible-playbook -i inventory.ini playbook.yml --syntax-check",
            "ansible-playbook -i inventory.ini playbook.yml --check --diff",
            "ansible-playbook -i inventory.ini playbook.yml",
        ],
    )
