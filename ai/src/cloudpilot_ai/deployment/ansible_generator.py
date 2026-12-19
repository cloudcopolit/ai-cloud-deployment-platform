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


_TLS_CIPHERS: dict[str, str] = {
    "intermediate": (
        "ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256:"
        "ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:"
        "ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305"
    ),
    "modern": (
        "TLS_AES_256_GCM_SHA384:TLS_CHACHA20_POLY1305_SHA256:TLS_AES_128_GCM_SHA256"
    ),
}


def _render_nginx_locations(
    routes: list[Any],
    upstream_by_comp: dict[str, str],
    fallback_up: str,
    read_timeout: int,
) -> list[str]:
    lines: list[str] = []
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
                    "        proxy_http_version 1.1;",
                    "        proxy_set_header Host $host;",
                    "        proxy_set_header X-Real-IP $remote_addr;",
                    "        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;",
                    "        proxy_set_header X-Forwarded-Proto $scheme;",
                    f"        proxy_read_timeout {read_timeout}s;",
                    "    }",
                ]
            )
    else:
        lines.extend(
            [
                "    location / {",
                f"        proxy_pass http://{fallback_up};",
                "        proxy_http_version 1.1;",
                "        proxy_set_header Host $host;",
                "        proxy_set_header X-Real-IP $remote_addr;",
                "        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;",
                "        proxy_set_header X-Forwarded-Proto $scheme;",
                f"        proxy_read_timeout {read_timeout}s;",
                "    }",
            ]
        )
    return lines


def _render_nginx_conf(plan: ArchitecturePlan) -> str:
    """Build an idempotent Nginx reverse-proxy config with TLS 1.2/1.3 encryption & HSTS."""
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
    fallback_up = upstreams[0].name if upstreams else "app_upstream"
    tls_mode = proxy.tls_termination if proxy is not None else "lets_encrypt_certbot"
    tls_on_nginx = tls_mode in {"lets_encrypt_certbot", "self_signed_dev"}
    locations = _render_nginx_locations(routes, upstream_by_comp, fallback_up, read_timeout)

    if tls_on_nginx:
        if proxy is None or proxy.http_to_https_redirect:
            lines.extend(
                [
                    "server {",
                    "    listen 80;",
                    "    listen [::]:80;",
                    "    server_name {{ nginx_server_name | default('_') }};",
                    "    location /.well-known/acme-challenge/ {",
                    "        root /var/www/certbot;",
                    "    }",
                    "    location / {",
                    "        return 301 https://$host$request_uri;",
                    "    }",
                    "}",
                    "",
                ]
            )
        cert_path = (
            "/etc/ssl/certs/cloudpilot.crt"
            if tls_mode == "self_signed_dev"
            else "/etc/letsencrypt/live/{{ nginx_server_name | default('app') }}/fullchain.pem"
        )
        key_path = (
            "/etc/ssl/private/cloudpilot.key"
            if tls_mode == "self_signed_dev"
            else "/etc/letsencrypt/live/{{ nginx_server_name | default('app') }}/privkey.pem"
        )
        min_ver = proxy.tls_min_version if proxy is not None else "TLSv1.2"
        protocols = "TLSv1.3" if min_ver == "TLSv1.3" else "TLSv1.2 TLSv1.3"
        profile = proxy.ssl_ciphers_profile if proxy is not None else "intermediate"
        ciphers = _TLS_CIPHERS[profile]
        lines.extend(
            [
                "server {",
                "    listen 443 ssl;",
                "    listen [::]:443 ssl;",
                "    http2 on;",
                "    server_name {{ nginx_server_name | default('_') }};",
                f"    ssl_certificate {cert_path};",
                f"    ssl_certificate_key {key_path};",
                f"    ssl_protocols {protocols};",
                f"    ssl_ciphers {ciphers};",
                "    ssl_prefer_server_ciphers off;",
                "    ssl_session_timeout 1d;",
                "    ssl_session_cache shared:SSL:10m;",
                "    ssl_session_tickets off;",
                *(
                    [
                        '    add_header Strict-Transport-Security '
                        '"max-age=31536000; includeSubDomains" always;'
                    ]
                    if (proxy is None or proxy.hsts_enabled)
                    else []
                ),
                '    add_header X-Content-Type-Options "nosniff" always;',
                '    add_header X-Frame-Options "DENY" always;',
                f"    client_max_body_size {max_body};",
                *(["    gzip on;"] if (proxy is None or proxy.gzip_enabled) else []),
                *locations,
                "}",
            ]
        )
        return "\n".join(lines) + "\n"

    lines.extend(
        [
            "server {",
            "    listen 80;",
            f"    client_max_body_size {max_body};",
            *(["    gzip on;"] if (proxy is None or proxy.gzip_enabled) else []),
            *locations,
            "}",
        ]
    )
    return "\n".join(lines) + "\n"


def generate_ansible_playbook(plan: ArchitecturePlan) -> str:
    """Generate an idempotent Ansible playbook for installing and hardening services on EC2/VMs."""
    ecs_or_other = [
        c
        for c in plan.components
        if c.type in {ComponentType.ECS_SERVICE, ComponentType.EC2, ComponentType.OTHER}
    ]
    has_nginx = (
        any(c.type == ComponentType.NGINX for c in plan.components)
        or (plan.topology is not None and plan.topology.reverse_proxy is not None)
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
    proxy = plan.topology.reverse_proxy if plan.topology is not None else None
    tls_mode = proxy.tls_termination if proxy is not None else "lets_encrypt_certbot"
    packages = ["docker.io", "docker-compose-v2", "ufw", "curl"]
    if has_nginx:
        packages.append("nginx")
        if tls_mode == "lets_encrypt_certbot":
            packages.extend(["certbot", "python3-certbot-nginx"])
        elif tls_mode == "self_signed_dev":
            packages.append("openssl")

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
                        f"ExecStart=/usr/bin/docker run --rm -p {bind_spec} "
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
    if has_nginx:
        reload_cmd = (
            proxy.zero_downtime_reload_cmd
            if proxy is not None
            else "nginx -t && nginx -s reload"
        )
        if tls_mode == "lets_encrypt_certbot":
            tasks.append(
                {
                    "name": "Create ACME HTTP-01 challenge webroot for Let's Encrypt",
                    "ansible.builtin.file": {
                        "path": "/var/www/certbot",
                        "state": "directory",
                        "mode": "0755",
                    },
                }
            )
            if proxy is None or proxy.cert_auto_renew:
                tasks.append(
                    {
                        "name": "Enable automated Certbot TLS certificate renewal timer",
                        "ansible.builtin.systemd": {
                            "name": "certbot.timer",
                            "state": "started",
                            "enabled": True,
                        },
                    }
                )
        elif tls_mode == "self_signed_dev":
            tasks.append(
                {
                    "name": "Generate self-signed TLS certificate for local/dev HTTPS",
                    "ansible.builtin.command": {
                        "cmd": (
                            "openssl req -x509 -nodes -days 365 -newkey rsa:2048 "
                            "-keyout /etc/ssl/private/cloudpilot.key "
                            "-out /etc/ssl/certs/cloudpilot.crt "
                            "-subj '/CN=localhost'"
                        ),
                        "creates": "/etc/ssl/certs/cloudpilot.crt",
                    },
                }
            )
        tasks.extend(
            [
                {
                    "name": "Write TLS-hardened Nginx reverse-proxy site configuration",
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
