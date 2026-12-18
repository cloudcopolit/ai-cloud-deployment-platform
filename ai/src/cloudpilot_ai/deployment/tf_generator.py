"""Phase 4: Terraform HCL generator and structural validator from ArchitecturePlan."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from cloudpilot_ai.contracts import ArchitecturePlan, ComponentType
from cloudpilot_ai.deployment.cfn_generator import (
    DeploymentArtifact,
    NetworkMode,
    TemplateValidationIssue,
    TemplateValidationResult,
)
from cloudpilot_ai.deployment.deployment_binding import ecs_bindings, health_path


def _tf_name(component_id: str) -> str:
    cleaned = re.sub(r"[^a-z0-9_]+", "_", component_id.lower()).strip("_") or "res"
    return cleaned if cleaned[0].isalpha() else f"r_{cleaned}"


def generate_tf_template(
    plan: ArchitecturePlan,
    *,
    network_mode: NetworkMode = "managed",
) -> str:
    """Convert an ArchitecturePlan into a parameterized AWS Terraform HCL configuration."""
    blocks: list[str] = [
        'terraform {\n  required_version = ">= 1.5.0"\n  required_providers {\n'
        '    aws = {\n      source  = "hashicorp/aws"\n      version = "~> 5.0"\n    }\n'
        "  }\n}\n",
        'provider "aws" {\n  region = var.aws_region\n}\n',
        f'variable "aws_region" {{\n  type    = string\n  default = "{plan.region}"\n}}\n',
        'variable "deployment_environment" {\n  type    = string\n  default = "production"\n}\n',
    ]

    bindings = ecs_bindings(plan)
    vpc_comp = next((c for c in plan.components if c.type == ComponentType.VPC), None)
    ecs_comp = next((c for c in plan.components if c.type == ComponentType.ECS_SERVICE), None)
    rds_comp = next((c for c in plan.components if c.type == ComponentType.RDS), None)
    has_alb = any(c.type == ComponentType.ALB for c in plan.components)
    has_nginx = any(c.type == ComponentType.NGINX for c in plan.components)
    safety = plan.deployment_safety
    dereg_delay = safety.deregistration_delay_sec if safety is not None else 30
    hc_by_comp = {hc.component_id: hc for hc in safety.health_checks} if safety is not None else {}
    ingress_routes = plan.topology.ingress_routes if plan.topology is not None else []
    route_tg_map: dict[str, str] = {}
    dm = plan.deployment_manager
    rollback_alarm_names = (
        [a.alarm_name for a in dm.rollout_alarms if a.triggers_rollback] if dm is not None else []
    )

    if ecs_comp is not None:
        blocks.extend(
            [
                'data "aws_caller_identity" "current" {}\n',
                'data "aws_partition" "current" {}\n',
            ]
        )
        min_cap = int(
            str(ecs_comp.config.get("min_capacity") or ecs_comp.config.get("desired_count") or 1)
        )
        max_cap = int(str(ecs_comp.config.get("max_capacity") or max(min_cap, 2)))
        blocks.append(
            f'variable "min_capacity" {{\n  type    = number\n  default = {min_cap}\n}}\n\n'
            f'variable "max_capacity" {{\n  type    = number\n  default = {max_cap}\n}}\n'
        )
    if rds_comp is not None:
        inst_class = str(rds_comp.config.get("instance_class") or "db.t4g.micro")
        is_ha = bool(
            rds_comp.config.get("multi_az")
            or (plan.workload_profile and plan.workload_profile.availability_target >= 99.95)
        )
        multi_az = "true" if is_ha else "false"
        blocks.append(
            'variable "db_master_password" {\n  type      = string\n  sensitive = true\n}\n\n'
            f'variable "db_instance_class" {{\n  type    = string\n'
            f'  default = "{inst_class}"\n}}\n\n'
            f'variable "multi_az" {{\n  type    = bool\n  default = {multi_az}\n}}\n'
        )

    vpc_expr = "aws_vpc.main.id"
    subnet_list_expr = "[aws_subnet.public_a.id, aws_subnet.public_b.id]"
    private_subnet_list_expr = "[aws_subnet.private_a.id, aws_subnet.private_b.id]"
    if vpc_comp is not None:
        if network_mode == "managed":
            cidr = str(vpc_comp.config.get("cidr") or "10.42.0.0/16")
            blocks.append(
                f'resource "aws_vpc" "main" {{\n  cidr_block           = "{cidr}"\n'
                "  enable_dns_hostnames = true\n  enable_dns_support   = true\n}\n\n"
                'resource "aws_internet_gateway" "main" {\n  vpc_id = aws_vpc.main.id\n}\n\n'
                'resource "aws_subnet" "public_a" {\n'
                "  vpc_id                  = aws_vpc.main.id\n"
                f'  availability_zone       = "{plan.region}a"\n'
                '  cidr_block              = "10.42.1.0/24"\n'
                "  map_public_ip_on_launch = true\n}\n\n"
                'resource "aws_subnet" "public_b" {\n'
                "  vpc_id                  = aws_vpc.main.id\n"
                f'  availability_zone       = "{plan.region}b"\n'
                '  cidr_block              = "10.42.2.0/24"\n'
                "  map_public_ip_on_launch = true\n}\n\n"
                'resource "aws_subnet" "private_a" {\n'
                "  vpc_id            = aws_vpc.main.id\n"
                f'  availability_zone = "{plan.region}a"\n'
                '  cidr_block        = "10.42.11.0/24"\n}\n\n'
                'resource "aws_subnet" "private_b" {\n'
                "  vpc_id            = aws_vpc.main.id\n"
                f'  availability_zone = "{plan.region}b"\n'
                '  cidr_block        = "10.42.12.0/24"\n}\n'
            )
        else:
            blocks.append(
                'variable "existing_vpc_id" {\n  type = string\n}\n\n'
                'variable "existing_subnet_ids" {\n  type = list(string)\n}\n'
            )
            vpc_expr = "var.existing_vpc_id"
            subnet_list_expr = "var.existing_subnet_ids"
            private_subnet_list_expr = "var.existing_subnet_ids"

    if has_alb and vpc_comp is not None:
        blocks.append(
            f'resource "aws_security_group" "alb" {{\n'
            f'  name   = "cloudpilot-alb-sg"\n  vpc_id = {vpc_expr}\n'
            '  ingress {\n    from_port   = 80\n    to_port     = 80\n    protocol    = "tcp"\n'
            '    cidr_blocks = ["0.0.0.0/0"]\n  }\n'
            '  egress {\n    from_port   = 0\n    to_port     = 0\n    protocol    = "-1"\n'
            '    cidr_blocks = ["0.0.0.0/0"]\n  }\n}\n'
        )
    if ecs_comp is not None and vpc_comp is not None:
        app_port = int(str(ecs_comp.config.get("port") or 8000))
        sg_src = (
            "security_groups = [aws_security_group.alb.id]"
            if has_alb
            else 'cidr_blocks     = ["10.42.0.0/16"]'
        )
        blocks.append(
            f'resource "aws_security_group" "service" {{\n'
            f'  name   = "cloudpilot-svc-sg"\n  vpc_id = {vpc_expr}\n'
            f"  ingress {{\n    from_port       = {app_port}\n    to_port         = {app_port}\n"
            f'    protocol        = "tcp"\n    {sg_src}\n  }}\n'
            '  egress {\n    from_port   = 0\n    to_port     = 0\n    protocol    = "-1"\n'
            '    cidr_blocks = ["0.0.0.0/0"]\n  }\n}\n'
        )

    for comp in plan.components:
        if comp.type == ComponentType.VPC:
            continue
        name = _tf_name(comp.id)
        if comp.type == ComponentType.ALB:
            default_route = next(
                (r for r in ingress_routes if r.match_type == "default"),
                ingress_routes[0] if ingress_routes else None,
            )
            tport = (
                default_route.target_port
                if default_route is not None
                else int(str(comp.config.get("target_port") or 8000))
            )
            default_hc = (
                hc_by_comp.get(default_route.target_component_id)
                if default_route is not None
                else None
            )
            path = json.dumps(
                default_hc.path
                if default_hc is not None and default_hc.path
                else (
                    default_route.health_check_path
                    if default_route is not None
                    else health_path(comp)
                )
            )
            hc_interval = default_hc.interval_sec if default_hc is not None else 15
            hc_timeout = default_hc.timeout_sec if default_hc is not None else 5
            hc_healthy = default_hc.healthy_threshold if default_hc is not None else 2
            hc_unhealthy = default_hc.unhealthy_threshold if default_hc is not None else 3
            if default_route is not None:
                route_tg_map[default_route.target_component_id] = f"{name}_tg"

            blocks.append(
                f'resource "aws_lb" "{name}" {{\n  name               = "{name}"\n'
                '  load_balancer_type = "application"\n'
                f"  subnets            = {subnet_list_expr}\n"
                "  security_groups    = [aws_security_group.alb.id]\n}\n\n"
                f'resource "aws_lb_target_group" "{name}_tg" {{\n'
                f'  name                 = "{name}-tg"\n'
                f"  port                 = {tport}\n"
                f'  protocol             = "HTTP"\n  target_type          = "ip"\n'
                f"  vpc_id               = {vpc_expr}\n"
                f"  deregistration_delay = {dereg_delay}\n"
                "  health_check {\n"
                f"    path = {path}\n"
                f"    interval = {hc_interval}\n"
                f"    timeout = {hc_timeout}\n"
                f"    healthy_threshold = {hc_healthy}\n"
                f"    unhealthy_threshold = {hc_unhealthy}\n"
                "  }\n}\n\n"
                f'resource "aws_lb_listener" "{name}" {{\n'
                f"  load_balancer_arn = aws_lb.{name}.arn\n"
                '  port = 80\n  protocol = "HTTP"\n'
                '  default_action {\n    type = "forward"\n'
                f"    target_group_arn = aws_lb_target_group.{name}_tg.arn\n  }}\n}}\n"
            )
            extra_routes = [
                r
                for r in ingress_routes
                if default_route is None
                or r.target_component_id != default_route.target_component_id
            ]
            for route in extra_routes:
                r_tf = _tf_name(route.target_component_id)
                tg_res = f"{name}_{r_tf}_tg"
                route_tg_map[route.target_component_id] = tg_res
                r_hc = hc_by_comp.get(route.target_component_id)
                r_path = json.dumps(
                    r_hc.path if r_hc is not None and r_hc.path else route.health_check_path
                )
                r_interval = r_hc.interval_sec if r_hc is not None else 15
                r_timeout = r_hc.timeout_sec if r_hc is not None else 5
                r_healthy = r_hc.healthy_threshold if r_hc is not None else 2
                r_unhealthy = r_hc.unhealthy_threshold if r_hc is not None else 3
                blocks.append(
                    f'resource "aws_lb_target_group" "{tg_res}" {{\n'
                    f'  name                 = "{r_tf[:26]}-tg"\n'
                    f"  port                 = {route.target_port}\n"
                    f'  protocol             = "HTTP"\n  target_type          = "ip"\n'
                    f"  vpc_id               = {vpc_expr}\n"
                    f"  deregistration_delay = {dereg_delay}\n"
                    "  health_check {\n"
                    f"    path = {r_path}\n"
                    f"    interval = {r_interval}\n"
                    f"    timeout = {r_timeout}\n"
                    f"    healthy_threshold = {r_healthy}\n"
                    f"    unhealthy_threshold = {r_unhealthy}\n"
                    "  }\n}\n\n"
                    f'resource "aws_lb_listener_rule" "{name}_{r_tf}" {{\n'
                    f"  listener_arn = aws_lb_listener.{name}.arn\n"
                    f"  priority     = {route.priority}\n"
                    '  action {\n    type             = "forward"\n'
                    f"    target_group_arn = aws_lb_target_group.{tg_res}.arn\n  }}\n"
                    "  condition {\n    path_pattern {\n"
                    f"      values = [{json.dumps(route.path_pattern)}]\n"
                    "    }\n  }\n}\n"
                )
        elif comp.type == ComponentType.ECS_SERVICE:
            binding = bindings[comp.id]
            image = (
                "${data.aws_caller_identity.current.account_id}.dkr.ecr."
                "${var.aws_region}.${data.aws_partition.current.dns_suffix}/"
                + binding.repository
                + ":${var."
                + binding.tf_image_tag
                + "}"
            )
            blocks.append(
                f'variable "{binding.tf_image_tag}" {{\n'
                '  type    = string\n  default = "latest"\n}\n\n'
                f'variable "{binding.tf_image_digest}" {{\n'
                '  type    = string\n  default = ""\n}\n'
            )
            port = int(str(comp.config.get("port") or 8000))
            cpu = int(str(comp.config.get("cpu") or 256))
            mem = int(str(comp.config.get("memory") or 512))
            min_healthy = int(
                str(
                    comp.config.get("deployment_minimum_healthy_percent")
                    if comp.config.get("deployment_minimum_healthy_percent") is not None
                    else (safety.minimum_healthy_percent if safety is not None else 100)
                )
            )
            max_percent = int(
                str(
                    comp.config.get("deployment_maximum_percent")
                    if comp.config.get("deployment_maximum_percent") is not None
                    else (safety.maximum_percent if safety is not None else 200)
                )
            )
            enable_cb = bool(
                comp.config.get("circuit_breaker_rollback")
                if comp.config.get("circuit_breaker_rollback") is not None
                else (safety.rollback.automatic_rollback if safety is not None else True)
            )
            comp_hc = hc_by_comp.get(comp.id)
            grace_sec = comp_hc.startup_grace_period_sec if comp_hc is not None else 60
            alb = next(
                (
                    _tf_name(dep)
                    for dep in comp.depends_on
                    if any(c.id == dep and c.type == ComponentType.ALB for c in plan.components)
                ),
                None,
            )
            service_network = (
                f"  deployment_minimum_healthy_percent = {min_healthy}\n"
                f"  deployment_maximum_percent         = {max_percent}\n"
            )
            if enable_cb:
                service_network += (
                    "  deployment_circuit_breaker {\n"
                    "    enable   = true\n"
                    "    rollback = true\n"
                    "  }\n"
                )
            if rollback_alarm_names:
                service_network += (
                    "  alarms {\n"
                    "    enable      = true\n"
                    "    rollback    = true\n"
                    f"    alarm_names = {json.dumps(rollback_alarm_names)}\n"
                    "  }\n"
                )
            if vpc_comp is not None:
                service_network += (
                    f"  network_configuration {{\n    subnets = {subnet_list_expr}\n"
                    "    security_groups = [aws_security_group.service.id]\n"
                    "    assign_public_ip = true\n  }\n"
                )
            if alb is not None:
                tg_ref = route_tg_map.get(comp.id, f"{alb}_tg")
                service_network += (
                    f"  health_check_grace_period_seconds = {grace_sec}\n"
                    f"  load_balancer {{\n    target_group_arn = aws_lb_target_group.{tg_ref}.arn\n"
                    f'    container_name = "{binding.service}"\n    container_port = {port}\n'
                    f"  }}\n  depends_on = [aws_lb_listener.{alb}]\n"
                )
            eph_gb_raw = comp.config.get("ephemeral_storage_gb")
            eph_block = (
                f"  ephemeral_storage {{\n    size_in_gib = {int(str(eph_gb_raw))}\n  }}\n"
                if eph_gb_raw is not None
                else ""
            )
            blocks.append(
                f'resource "aws_iam_role" "{name}_ecs_execution" {{\n'
                '  assume_role_policy = jsonencode({\n    Version = "2012-10-17"\n'
                '    Statement = [{Effect = "Allow", Action = "sts:AssumeRole", '
                'Principal = {Service = "ecs-tasks.amazonaws.com"}}]\n  })\n}\n'
                f'resource "aws_iam_role_policy_attachment" "{name}_ecs_execution" {{\n'
                f"  role = aws_iam_role.{name}_ecs_execution.name\n"
                '  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/'
                'service-role/AmazonECSTaskExecutionRolePolicy"\n}\n'
                f'resource "aws_ecs_cluster" "{name}" {{\n  name = "{binding.cluster}"\n}}\n\n'
                f'resource "aws_ecs_task_definition" "{name}" {{\n'
                f'  family                   = "{comp.id}"\n'
                '  network_mode             = "awsvpc"\n'
                '  requires_compatibilities = ["FARGATE"]\n'
                f"  execution_role_arn = aws_iam_role.{name}_ecs_execution.arn\n"
                f'  cpu                      = "{cpu}"\n  memory                   = "{mem}"\n'
                f"{eph_block}"
                '  runtime_platform {\n    operating_system_family = "LINUX"\n'
                f'    cpu_architecture = "{binding.architecture}"\n  }}\n'
                f'  container_definitions = jsonencode([{{\n    name         = "{comp.id}"\n'
                f'    image        = var.{binding.tf_image_digest} != "" ? '
                f'var.{binding.tf_image_digest} : "{image}"\n'
                f"    portMappings = [{{ containerPort = {port} }}]\n"
                "  }])\n}\n\n"
                f'resource "aws_ecs_service" "{name}" {{\n  name            = "{comp.id}"\n'
                f"  cluster         = aws_ecs_cluster.{name}.id\n"
                f"  task_definition = aws_ecs_task_definition.{name}.arn\n"
                "  desired_count   = var.min_capacity\n"
                '  launch_type     = "FARGATE"\n'
                f"{service_network}}}\n"
            )
        elif comp.type == ComponentType.RDS:
            engine = str(comp.config.get("engine") or "postgres")
            if "aurora" in engine.lower():
                blocks.append(
                    f'resource "aws_rds_cluster" "{name}" {{\n'
                    f'  cluster_identifier = "{name}"\n'
                    '  engine             = "aurora-postgresql"\n'
                    '  master_username    = "cloudpilot"\n'
                    "  master_password    = var.db_master_password\n"
                    "  storage_encrypted  = true\n}\n"
                )
            else:
                pg_engine = "postgres" if engine == "postgresql" else engine
                sgb = int(str(comp.config.get("storage_gb") or 20))
                blocks.append(
                    f'resource "aws_db_instance" "{name}" {{\n  identifier        = "{name}"\n'
                    f'  engine            = "{pg_engine}"\n'
                    "  instance_class    = var.db_instance_class\n"
                    f"  allocated_storage = {sgb}\n"
                    '  storage_type      = "gp3"\n'
                    "  multi_az          = var.multi_az\n"
                    '  username          = "cloudpilot"\n'
                    "  password          = var.db_master_password\n"
                    "  storage_encrypted = true\n}\n"
                )
        elif comp.type == ComponentType.ELASTICACHE:
            engine = str(comp.config.get("engine") or "redis").lower()
            ntype = str(comp.config.get("node_type") or "cache.t4g.micro")
            is_multi_az = bool(comp.config.get("multi_az"))
            num_nodes = max(
                1, int(str(comp.config.get("num_cache_nodes") or (2 if is_multi_az else 1)))
            )
            cache_port = 11211 if engine == "memcached" else 6379
            net_lines = ""
            if vpc_comp is not None:
                cache_sg_src = (
                    "security_groups = [aws_security_group.service.id]"
                    if ecs_comp is not None
                    else 'cidr_blocks     = ["10.42.0.0/16"]'
                )
                blocks.append(
                    f'resource "aws_security_group" "{name}_sg" {{\n'
                    f'  name   = "cloudpilot-{name}-sg"\n  vpc_id = {vpc_expr}\n'
                    f"  ingress {{\n    from_port       = {cache_port}\n"
                    f'    to_port         = {cache_port}\n    protocol        = "tcp"\n'
                    f"    {cache_sg_src}\n  }}\n"
                    "  egress {\n    from_port   = 0\n    to_port     = 0\n"
                    '    protocol    = "-1"\n    cidr_blocks = ["0.0.0.0/0"]\n  }\n}\n\n'
                    f'resource "aws_elasticache_subnet_group" "{name}_subnets" {{\n'
                    f'  name       = "cloudpilot-{name}-subnets"\n'
                    f"  subnet_ids = {private_subnet_list_expr}\n}}\n"
                )
                net_lines = (
                    f"  subnet_group_name  = aws_elasticache_subnet_group.{name}_subnets.name\n"
                    f"  security_group_ids = [aws_security_group.{name}_sg.id]\n"
                )
            if engine == "redis" and (is_multi_az or num_nodes > 1):
                blocks.append(
                    f'resource "aws_elasticache_replication_group" "{name}" {{\n'
                    f'  replication_group_id       = "{name}"\n'
                    '  description                = "CloudPilot Multi-AZ Redis replication group"\n'
                    '  engine                     = "redis"\n'
                    f'  node_type                  = "{ntype}"\n'
                    f"  num_cache_clusters         = {max(2, num_nodes)}\n"
                    "  automatic_failover_enabled = true\n"
                    "  multi_az_enabled           = true\n"
                    "  at_rest_encryption_enabled = true\n"
                    "  transit_encryption_enabled = true\n"
                    f"{net_lines}}}\n"
                )
            else:
                blocks.append(
                    f'resource "aws_elasticache_cluster" "{name}" {{\n'
                    f'  cluster_id      = "{name}"\n'
                    f'  engine          = "{engine}"\n  node_type       = "{ntype}"\n'
                    f"  num_cache_nodes = {num_nodes}\n"
                    f"{net_lines}}}\n"
                )
        elif comp.type == ComponentType.S3:
            blocks.append(
                f'resource "aws_s3_bucket" "{name}" {{\n  bucket_prefix = "{name}-"\n}}\n'
            )
        elif comp.type == ComponentType.EFS:
            perf_mode = str(comp.config.get("performance_mode") or "generalPurpose")
            tput_mode = str(comp.config.get("throughput_mode") or "bursting")
            blocks.append(
                f'resource "aws_efs_file_system" "{name}" {{\n'
                "  encrypted        = true\n"
                f'  performance_mode = "{perf_mode}"\n'
                f'  throughput_mode  = "{tput_mode}"\n}}\n'
            )
            if vpc_comp is not None:
                efs_sg_src = (
                    "security_groups = [aws_security_group.service.id]"
                    if ecs_comp is not None
                    else 'cidr_blocks     = ["10.42.0.0/16"]'
                )
                blocks.append(
                    f'resource "aws_security_group" "{name}_sg" {{\n'
                    f'  name   = "cloudpilot-{name}-sg"\n  vpc_id = {vpc_expr}\n'
                    "  ingress {\n    from_port       = 2049\n    to_port         = 2049\n"
                    f'    protocol        = "tcp"\n    {efs_sg_src}\n  }}\n'
                    "  egress {\n    from_port   = 0\n    to_port     = 0\n"
                    '    protocol    = "-1"\n    cidr_blocks = ["0.0.0.0/0"]\n  }\n}\n'
                )
                if network_mode == "managed":
                    for az_lbl in ("private_a", "private_b"):
                        blocks.append(
                            f'resource "aws_efs_mount_target" "{name}_{az_lbl}" {{\n'
                            f"  file_system_id  = aws_efs_file_system.{name}.id\n"
                            f"  subnet_id       = aws_subnet.{az_lbl}.id\n"
                            f"  security_groups = [aws_security_group.{name}_sg.id]\n}}\n"
                        )
        elif comp.type == ComponentType.CLOUDFRONT:
            origin_type = str(comp.config.get("origin_type") or "s3")
            default_ttl = int(str(comp.config.get("default_ttl_sec") or 300))
            alb_comp = next((c for c in plan.components if c.type == ComponentType.ALB), None)
            if origin_type == "alb" and alb_comp is not None:
                alb_tf = _tf_name(alb_comp.id)
                blocks.append(
                    f'resource "aws_cloudfront_distribution" "{name}" {{\n  enabled = true\n'
                    f"  origin {{\n    domain_name = aws_lb.{alb_tf}.dns_name\n"
                    '    origin_id   = "alb-origin"\n'
                    "    custom_origin_config {\n"
                    "      http_port              = 80\n"
                    "      https_port             = 443\n"
                    '      origin_protocol_policy = "http-only"\n'
                    '      origin_ssl_protocols   = ["TLSv1.2"]\n'
                    "    }\n  }\n"
                    '  default_cache_behavior {\n    allowed_methods        = ["GET", "HEAD"]\n'
                    '    cached_methods         = ["GET", "HEAD"]\n'
                    '    target_origin_id       = "alb-origin"\n'
                    '    viewer_protocol_policy = "redirect-to-https"\n'
                    f"    default_ttl            = {default_ttl}\n  }}\n"
                    "  restrictions {\n    geo_restriction {\n"
                    '      restriction_type = "none"\n    }\n  }\n'
                    "  viewer_certificate {\n    cloudfront_default_certificate = true\n  }\n}\n"
                )
            else:
                blocks.append(
                    f'resource "aws_cloudfront_distribution" "{name}" {{\n  enabled = true\n'
                    '  default_cache_behavior {\n    allowed_methods        = ["GET", "HEAD"]\n'
                    '    cached_methods         = ["GET", "HEAD"]\n'
                    '    target_origin_id       = "s3-origin"\n'
                    '    viewer_protocol_policy = "redirect-to-https"\n'
                    f"    default_ttl            = {default_ttl}\n  }}\n"
                    "  restrictions {\n    geo_restriction {\n"
                    '      restriction_type = "none"\n    }\n  }\n'
                    "  viewer_certificate {\n    cloudfront_default_certificate = true\n  }\n}\n"
                )
        elif comp.type == ComponentType.ECR:
            mutability = str(comp.config.get("image_tag_mutability") or "IMMUTABLE")
            blocks.append(
                f'resource "aws_ecr_repository" "{name}" {{\n'
                f'  name                 = "{comp.id}"\n'
                f'  image_tag_mutability = "{mutability}"\n'
                "  image_scanning_configuration {\n"
                "    scan_on_push = true\n"
                "  }\n}\n"
            )
        elif comp.type == ComponentType.SECRETS_MANAGER:
            blocks.append(
                f'resource "aws_secretsmanager_secret" "{name}" {{\n'
                f'  name = "cloudpilot/{comp.id}"\n}}\n'
            )
        elif comp.type == ComponentType.CLOUDWATCH:
            ret = int(str(comp.config.get("retention_days") or 14))
            blocks.append(
                f'resource "aws_cloudwatch_log_group" "{name}" {{\n'
                f'  name              = "/cloudpilot/{comp.id}"\n'
                f"  retention_in_days = {ret}\n}}\n"
            )
        elif comp.type == ComponentType.SQS:
            blocks.append(f'resource "aws_sqs_queue" "{name}" {{\n  name = "{comp.id}"\n}}\n')
        elif comp.type == ComponentType.LAMBDA:
            mem_mb = int(str(comp.config.get("memory_mb") or 512))
            blocks.append(
                f'resource "aws_lambda_function" "{name}" {{\n  function_name = "{comp.id}"\n'
                '  runtime       = "python3.12"\n  handler       = "app.handler"\n'
                '  role          = "arn:aws:iam::123456789012:role/lambda-exec"\n'
                f"  memory_size   = {mem_mb}\n}}\n"
            )
        elif comp.config.get("kind") == "dynamodb":
            blocks.append(
                f'resource "aws_dynamodb_table" "{name}" {{\n  name         = "{comp.id}"\n'
                '  billing_mode = "PAY_PER_REQUEST"\n  hash_key     = "pk"\n'
                '  attribute {\n    name = "pk"\n    type = "S"\n  }\n}\n'
            )
        elif comp.type == ComponentType.NGINX:
            if vpc_comp is not None:
                blocks.append(
                    f'resource "aws_security_group" "{name}_sg" {{\n'
                    f'  name   = "cloudpilot-{name}-sg"\n  vpc_id = {vpc_expr}\n'
                    "  ingress {\n    from_port   = 80\n    to_port     = 80\n"
                    '    protocol    = "tcp"\n    cidr_blocks = ["0.0.0.0/0"]\n  }\n'
                    "  ingress {\n    from_port   = 443\n    to_port     = 443\n"
                    '    protocol    = "tcp"\n    cidr_blocks = ["0.0.0.0/0"]\n  }\n'
                    "  egress {\n    from_port   = 0\n    to_port     = 0\n"
                    '    protocol    = "-1"\n    cidr_blocks = ["0.0.0.0/0"]\n  }\n}\n'
                )
        elif comp.type == ComponentType.EC2:
            itype = str(comp.config.get("instance_type") or "t4g.micro")
            root_gb = int(str(comp.config.get("root_volume_size_gb") or 20))
            root_iops = int(str(comp.config.get("root_volume_iops") or 3000))
            root_tput = int(str(comp.config.get("root_volume_throughput_mbps") or 125))
            nginx_comp = next((c for c in plan.components if c.type == ComponentType.NGINX), None)
            nginx_sg_line = (
                f"  vpc_security_group_ids = [aws_security_group.{_tf_name(nginx_comp.id)}_sg.id]\n"
                if (has_nginx and nginx_comp is not None and vpc_comp is not None)
                else ""
            )
            blocks.append(
                f'resource "aws_instance" "{name}" {{\n  ami           = "ami-0c55b159cbfafe1f0"\n'
                f'  instance_type = "{itype}"\n'
                f"{nginx_sg_line}"
                "  root_block_device {\n"
                '    volume_type = "gp3"\n'
                f"    volume_size = {root_gb}\n"
                f"    iops        = {root_iops}\n"
                f"    throughput  = {root_tput}\n"
                "    encrypted   = true\n  }\n}\n"
            )
        else:
            itype = str(comp.config.get("instance_type") or "t4g.micro")
            blocks.append(
                f'resource "aws_instance" "{name}" {{\n  ami           = "ami-0c55b159cbfafe1f0"\n'
                f'  instance_type = "{itype}"\n}}\n'
            )

    if dm is not None:
        for alarm in dm.rollout_alarms:
            tf_alarm_id = _tf_name(alarm.alarm_name)
            stat_key = "extended_statistic" if alarm.statistic in {"p95", "p99"} else "statistic"
            blocks.append(
                f'resource "aws_cloudwatch_metric_alarm" "{tf_alarm_id}" {{\n'
                f"  alarm_name          = {json.dumps(alarm.alarm_name)}\n"
                f"  alarm_description   = {json.dumps(alarm.rationale)}\n"
                f'  namespace           = "{alarm.namespace}"\n'
                f'  metric_name         = "{alarm.metric_name}"\n'
                f'  {stat_key:<19} = "{alarm.statistic}"\n'
                f'  comparison_operator = "{alarm.comparison_operator}"\n'
                f"  threshold           = {alarm.threshold}\n"
                f"  period              = {alarm.period_sec}\n"
                f"  evaluation_periods  = {alarm.evaluation_periods}\n"
                '  treat_missing_data  = "notBreaching"\n'
                "}\n"
            )

    return "\n".join(blocks)


def validate_tf_template(tf_hcl: str) -> TemplateValidationResult:
    """Validate Terraform HCL structure (balanced braces, provider, resource blocks)."""
    issues: list[TemplateValidationIssue] = []
    if 'provider "aws"' not in tf_hcl:
        issues.append(
            TemplateValidationIssue(
                severity="ERROR",
                code="TF_MISSING_PROVIDER",
                message='Missing provider "aws" block.',
            )
        )
    if 'resource "aws_' not in tf_hcl:
        issues.append(
            TemplateValidationIssue(
                severity="ERROR",
                code="TF_EMPTY_RESOURCES",
                message="Terraform template must define at least one aws_* resource.",
            )
        )
    if tf_hcl.count("{") != tf_hcl.count("}"):
        issues.append(
            TemplateValidationIssue(
                severity="ERROR",
                code="TF_UNBALANCED_BRACES",
                message="Unbalanced '{' and '}' in Terraform HCL.",
            )
        )

    tofu_bin = shutil.which("tofu") or shutil.which("terraform")
    if tofu_bin and not issues:
        with tempfile.TemporaryDirectory() as tmpdir:
            Path(tmpdir, "main.tf").write_text(tf_hcl, encoding="utf-8")
            proc = subprocess.run(  # noqa: S603 - fixed binary path + temp dir
                [tofu_bin, "fmt", "-check", "-no-color", tmpdir],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if proc.returncode not in (0, 3):
                issues.append(
                    TemplateValidationIssue(
                        severity="WARNING",
                        code="TF_FMT_WARNING",
                        message=proc.stderr[:200] or "Terraform fmt check flagged formatting.",
                    )
                )

    return TemplateValidationResult(
        valid=not any(i.severity == "ERROR" for i in issues),
        format="terraform",
        validator="builtin",
        issues=issues,
        cfn_lint_ran=False,
    )


def build_terraform_artifact(
    plan: ArchitecturePlan,
    *,
    stack_name: str = "cloudpilot-app",
    network_mode: NetworkMode = "managed",
) -> DeploymentArtifact:
    """Generate and validate Terraform HCL plus exact non-executing terraform/tofu commands."""
    tf_hcl = generate_tf_template(plan, network_mode=network_mode)
    validation = validate_tf_template(tf_hcl)
    return DeploymentArtifact(
        format="terraform",
        stack_name=stack_name,
        region=plan.region,
        network_mode=network_mode,
        template_yaml=tf_hcl,
        validation=validation,
        deploy_commands=[
            "terraform init",
            "terraform validate",
            f'terraform plan -var="aws_region={plan.region}" -out=tfplan',
            "terraform apply tfplan",
        ],
    )
