resource "aws_cloudwatch_log_group" "app" {
  name              = "/cloudpilot/${var.environment_id}"
  retention_in_days = var.log_retention_days
}

resource "aws_ecs_cluster" "this" {
  name = "${var.name_prefix}-cluster"
}

locals {
  secrets = concat(
    [for name in var.database_secret_arn == null ? [] : ["DATABASE_URL", "DB_PASSWORD"] :
      { name = name, valueFrom = "${var.database_secret_arn}:${name}::" }
      if !contains(try(var.app_secret.names, []), name)
    ],
    # pinned to one version: a release and its rollback always see the values they were made with
    [for name in try(var.app_secret.names, []) :
      { name = name, valueFrom = "${var.app_secret.arn}:${name}::${var.app_secret.version_id}" }
    ],
  )
}

resource "aws_ecs_task_definition" "app" {
  family                   = "${var.name_prefix}-app"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.cpu
  memory                   = var.memory
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn
  skip_destroy             = true # the previous revision must stay usable for rollbacks

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  container_definitions = jsonencode([{
    name         = "app"
    image        = var.image
    essential    = true
    portMappings = [{ containerPort = var.container_port, protocol = "tcp" }]
    environment  = [for name, value in merge(var.environment, { PORT = tostring(var.container_port) }) : { name = name, value = value }]
    secrets      = local.secrets
    linuxParameters = {
      initProcessEnabled = true # forwards stop signals and reaps child processes
    }
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.app.name
        awslogs-region        = var.region
        awslogs-stream-prefix = "app"
      }
    }
  }])
}

# The stack creates the service empty. CloudPilot's runner starts every release itself: first the
# release command (migrations) as a one-off task, then a rolling update. That is why the revision
# and the task count are not managed here.
resource "aws_ecs_service" "app" {
  name                               = "${var.name_prefix}-app"
  cluster                            = aws_ecs_cluster.this.id
  task_definition                    = aws_ecs_task_definition.app.arn
  desired_count                      = 0
  launch_type                        = "FARGATE"
  health_check_grace_period_seconds  = 60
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

  load_balancer {
    target_group_arn = var.target_group_arn
    container_name   = "app"
    container_port   = var.container_port
  }

  lifecycle {
    ignore_changes = [task_definition, desired_count]
  }

  depends_on = [aws_iam_role_policy_attachment.execution]
}
