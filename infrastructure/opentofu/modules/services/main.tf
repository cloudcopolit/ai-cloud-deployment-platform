resource "aws_cloudwatch_log_group" "this" {
  name              = "/cloudpilot/${var.environment_id}"
  retention_in_days = var.log_retention_days
}

resource "aws_ecs_cluster" "this" {
  name = "${var.name_prefix}-cluster"
}

locals {
  secrets = concat(
    [for name in var.database_secret == null ? [] : ["DATABASE_URL", "DB_PASSWORD"] :
      { name = name, valueFrom = "${var.database_secret.arn}:${name}::" }
      if !contains(try(var.app_secret.names, []), name)
    ],
    [for name, key in var.database_aliases : { name = name, valueFrom = "${var.database_secret.arn}:${key}::" }
      if !contains(concat(["DATABASE_URL", "DB_PASSWORD"], try(var.app_secret.names, [])), name)
    ],
    # pinned to one version: a release and its rollback always see the values they were made with
    [for name in try(var.app_secret.names, []) :
      { name = name, valueFrom = "${var.app_secret.arn}:${name}::${var.app_secret.version_id}" }
    ],
  )
  environment = {
    for name, service in var.services : name => {
      for key, value in merge(var.environment, service.environment, service.port == null ? {} : { PORT = tostring(service.port) }) :
      key => value if !contains(local.secrets[*].name, key) # ECS refuses a name that is both
    }
  }
}

resource "aws_ecs_task_definition" "this" {
  for_each                 = var.services
  family                   = "${var.name_prefix}-${each.key}"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = each.value.cpu
  memory                   = each.value.memory
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn
  skip_destroy             = true # the previous revision must stay usable for rollbacks

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  container_definitions = jsonencode([merge(
    {
      name         = "app"
      image        = each.value.image
      essential    = true
      portMappings = each.value.port == null ? [] : [{ containerPort = each.value.port, protocol = "tcp" }]
      environment  = [for name, value in local.environment[each.key] : { name = name, value = value }]
      secrets      = local.secrets
      linuxParameters = {
        initProcessEnabled = true # forwards stop signals and reaps child processes
      }
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-group         = aws_cloudwatch_log_group.this.name
          awslogs-region        = var.region
          awslogs-stream-prefix = each.key
        }
      }
    },
    each.value.command == null ? {} : { command = each.value.command },
  )])
}

# The stack creates every service empty. CloudPilot's runner starts each release itself: first the
# release commands (migrations) as one-off tasks, then a rolling update. That is why the revision
# and the task count are not managed here.
resource "aws_ecs_service" "this" {
  for_each        = var.services
  name            = "${var.name_prefix}-${each.key}"
  cluster         = aws_ecs_cluster.this.id
  task_definition = aws_ecs_task_definition.this[each.key].arn
  desired_count   = 0
  launch_type     = "FARGATE"
  # Spring's example needs 85 seconds to start on a quarter of a processor. Whoever is ready sooner is
  # used sooner; this is only how long ECS waits before it takes silence for a failure
  health_check_grace_period_seconds  = each.value.port == null ? null : 180
  deployment_minimum_healthy_percent = 100
  deployment_maximum_percent         = 200
  propagate_tags                     = "SERVICE"
  wait_for_steady_state              = false

  # a release that never becomes healthy is replaced by the previous one
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  network_configuration {
    subnets          = var.subnet_ids
    security_groups  = [var.security_group_id]
    assign_public_ip = true # no NAT gateway (ADR-024); the security group admits only the edge
  }

  dynamic "load_balancer" {
    for_each = each.value.port == null ? [] : [each.value.port]
    content {
      target_group_arn = var.target_group_arns[each.key]
      container_name   = "app"
      container_port   = load_balancer.value
    }
  }

  lifecycle {
    ignore_changes = [task_definition, desired_count]
  }

  depends_on = [aws_iam_role_policy_attachment.execution]
}
