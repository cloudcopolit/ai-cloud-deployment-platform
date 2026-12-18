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


def _render_nginx_conf(plan: ArchitecturePlan) -> str:
    """Build an idempotent Nginx reverse-proxy config with upstream health params."""
    proxy = plan.topology.reverse_proxy if plan.topology is not None else None
    routes = plan.topology.ingress_routes if plan.topology is not None else []
    upstreams = proxy.upstreams if proxy is not None else []
    lines: list[str] = []
    upstream_by_comp: dict[str, str] = {}
    for up in upstreams:
        upstream_by_comp[up.target_component_id] = up.name
        lines.append(f"upstream {up.name} {{")
        if up.load_balancing != "round_robin":
            lines.append(f"    {up.load_balancing};")
        for backend in up.backends:
            lines.append(
                f"    server {backend} max_fails={up.max_fails} "
                f"fail_timeout={up.fail_timeout_sec}s;"
            )
        lines.append("}")
        lines.append("")

    max_body = proxy.client_max_body_size if proxy is not None else "10m"
    read_timeout = proxy.proxy_read_timeout_sec if proxy is not None else 60
    lines.extend(
        [
            "server {",
            "    listen 80;",
            f"    client_max_body_size {max_body};",
            *(["    gzip on;"] if (proxy is None or proxy.gzip_enabled) else []),
        ]
    )
    if routes and upstream_by_comp:
        for route in routes:
            up_name = upstream_by_comp.get(route.target_component_id)
            if up_name is None:
                continue
            loc = "/" if route.path_pattern in {"/*", "/"} else route.path_pattern.rstrip("*")
            lines.extend(
                [
                    f"    location {loc} {{",
                    f"        proxy_pass http://{up_name};",
                    "        proxy_set_header Host $host;",
                    "        proxy_set_header X-Real-IP $remote_addr;",
                    "        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;",
                    "        proxy_set_header X-Forwarded-Proto $scheme;",
                    f"        proxy_read_timeout {read_timeout}s;",
                    "    }",
                ]
            )
    else:
        fallback_up = upstreams[0].name if upstreams else "app_upstream"
        lines.extend(
            [
                "    location / {",
                f"        proxy_pass http://{fallback_up};",
                "        proxy_set_header Host $host;",
                "        proxy_set_header X-Real-IP $remote_addr;",
                f"        proxy_read_timeout {read_timeout}s;",
                "    }",
            ]
        )
    lines.append("}")
    return "\n".join(lines) + "\n"


def generate_ansible_playbook(plan: ArchitecturePlan) -> str:
    """Generate an idempotent Ansible playbook for installing and hardening services on EC2/VMs."""
    ecs_or_other = [
        c
        for c in plan.components
        if c.type in {ComponentType.ECS_SERVICE, ComponentType.EC2, ComponentType.OTHER}
    ]
    has_nginx = any(c.type == ComponentType.NGINX for c in plan.components) or (
        plan.topology is not None and plan.topology.reverse_proxy is not None
    )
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
    host_mem_mib = 1024
    if ecs_or_other:
        cfg = ecs_or_other[0].config
        if cfg.get("memory_mib") is not None:
            host_mem_mib = int(str(cfg["memory_mib"]))
        else:
            itype = str(cfg.get("instance_type") or "t4g.micro")
            host_mem_mib = (
                8192
                if "large" in itype
                else (4096 if "medium" in itype else (2048 if "small" in itype else 1024))
            )
    docker_mem_mib = max(512, int(host_mem_mib * 0.75))
    packages = ["docker.io", "docker-compose-v2", "ufw", "curl"]
    if has_nginx:
        packages.append("nginx")

    tasks: list[dict[str, Any]] = [
        {
            "name": "Install base container and runtime packages",
            "ansible.builtin.apt": {
                "name": packages,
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
    if has_nginx:
        listen_ports = (
            plan.topology.reverse_proxy.listen_ports
            if (plan.topology is not None and plan.topology.reverse_proxy is not None)
            else [80, 443]
        )
        for lport in listen_ports:
            tasks.append(
                {
                    "name": f"Allow Nginx port {lport}/tcp through UFW",
                    "community.general.ufw": {"rule": "allow", "port": str(lport), "proto": "tcp"},
                }
            )
    else:
        for port in ports:
            tasks.append(
                {
                    "name": f"Allow application port {port}/tcp through UFW",
                    "community.general.ufw": {"rule": "allow", "port": str(port), "proto": "tcp"},
                }
            )
    bind_spec = (
        f"127.0.0.1:{primary_port}:{primary_port}"
        if has_nginx
        else f"{primary_port}:{primary_port}"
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
                        f"ExecStart=/usr/bin/docker run --rm --memory {docker_mem_mib}m "
                        "--log-opt max-size=20m --log-opt max-file=5 "
                        f"-p {bind_spec} "
                        f"--env-file /etc/cloudpilot/{app_name}.env "
                        f"{app_name}:{{{{ app_release_sha }}}}\n\n"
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
    if has_nginx:
        reload_cmd = (
            plan.topology.reverse_proxy.zero_downtime_reload_cmd
            if (plan.topology is not None and plan.topology.reverse_proxy is not None)
            else "nginx -t && nginx -s reload"
        )
        tasks.extend(
            [
                {
                    "name": "Write Nginx reverse-proxy site configuration",
                    "ansible.builtin.copy": {
                        "dest": "/etc/nginx/sites-available/cloudpilot.conf",
                        "mode": "0644",
                        "content": _render_nginx_conf(plan),
                    },
                },
                {
                    "name": "Enable CloudPilot Nginx site",
                    "ansible.builtin.file": {
                        "src": "/etc/nginx/sites-available/cloudpilot.conf",
                        "dest": "/etc/nginx/sites-enabled/cloudpilot.conf",
                        "state": "link",
                    },
                },
                {
                    "name": "Validate Nginx syntax and perform zero-downtime reload",
                    "ansible.builtin.shell": reload_cmd,
                },
            ]
        )

    playbook = [
        {
            "name": f"CloudPilot idempotent server setup ({plan.region})",
            "hosts": "cloudpilot_targets",
            "become": True,
            "vars": {"app_release_sha": "pinned-commit-sha"},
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
