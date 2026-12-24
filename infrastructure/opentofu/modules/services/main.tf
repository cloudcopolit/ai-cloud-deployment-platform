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
  # A container of a larger application gets what its authors gave it, and not everybody's.
  secrets_of = {
    for name, service in var.services : name => service.wired
    ? [for key, from in service.secrets : { name = key, valueFrom = from }] : local.secrets
  }
  environment = {
    for name, service in var.services : name => {
      for key, value in service.wired ? service.environment
      : merge(var.environment, service.environment, service.port == null ? {} : { PORT = tostring(service.port) }) :
      key => value if !contains(local.secrets_of[name][*].name, key) # ECS refuses a name that is both
    }
  }
  # every port once, however many names it has
  ports   = { for name, service in var.services : name => sort(distinct([for port in concat(values(service.ports), service.port == null ? [] : [service.port]) : tostring(port)])) }
  running = { for name, service in var.services : name => service if !service.job }
  # Visitors come over HTTPS, and nothing on their way can say so: CloudFront takes
  # X-Forwarded-Proto out, whoever put it in, and the balancer adds nothing. Without it Laravel
  # writes http:// links, Django refuses its forms, and Rails sends everybody to the page they are
  # on. So a small nginx in the same task says it. The application sees its neighbour on 127.0.0.1,
  # whom most frameworks believe without a setting (ADR-100).
  entered = { for name, service in local.running : name => service if service.public && service.port != null }
  entrances = {
    for name, service in local.entered : name => [{
      name         = "entrance"
      image        = var.entrance_image
      user         = "101" # nginx, not root
      essential    = true
      portMappings = [{ containerPort = var.entrance_port, protocol = "tcp" }]
      dependsOn    = [{ containerName = "app", condition = "START" }] # and so it ends first
      environment  = [{ name = "SETTINGS", value = templatefile("${path.module}/entrance.conf.tftpl", { port = var.entrance_port, application = service.port, host = service.host }) }]
      entryPoint   = ["sh", "-c"]
      command      = ["printf %s \"$SETTINGS\" > /tmp/entrance.conf && exec nginx -c /tmp/entrance.conf -g 'daemon off;'"]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-group         = aws_cloudwatch_log_group.this.name
          awslogs-region        = var.region
          awslogs-stream-prefix = "entrance-of-${name}"
        }
      }
    }]
  }
}

resource "aws_service_discovery_http_namespace" "this" {
  count       = var.names ? 1 : 0
  name        = var.name_prefix
  description = "Names of the containers of a CloudPilot environment"
}

resource "aws_ecs_task_definition" "this" {
  for_each                 = var.services
  family                   = "${var.name_prefix}-${each.key}"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = each.value.cpu
  memory                   = each.value.memory
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = length(each.value.buckets) > 0 ? aws_iam_role.with_buckets[each.key].arn : aws_iam_role.task.arn
  skip_destroy             = true # the previous revision must stay usable for rollbacks

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  dynamic "volume" {
    for_each = each.value.folders
    content {
      name = volume.key

      efs_volume_configuration {
        file_system_id     = var.file_system.id
        transit_encryption = "ENABLED"

        authorization_config {
          access_point_id = var.file_system.access_points[volume.key]
        }
      }
    }
  }

  container_definitions = jsonencode(concat([merge(
    {
      name         = "app"
      image        = each.value.image
      essential    = true
      portMappings = [for port in local.ports[each.key] : { containerPort = tonumber(port), protocol = "tcp", name = "p${port}" }]
      environment  = [for name, value in local.environment[each.key] : { name = name, value = value }]
      secrets      = local.secrets_of[each.key]
      linuxParameters = {
        initProcessEnabled = true # forwards stop signals and reaps child processes
      }
      # Fargate allows 65535 open files and not one more. Docker allows this many, and programs that
      # ask for 65536 on their start end there
      ulimits = [{ name = "nofile", softLimit = 65535, hardLimit = 1048576 }]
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
    each.value.entrypoint == null ? {} : { entryPoint = each.value.entrypoint },
    each.value.health_command == null ? {} : {
      healthCheck = { command = each.value.health_command, interval = 15, timeout = 10, retries = 4, startPeriod = 240 }
    },
    length(each.value.folders) == 0 ? {} : {
      mountPoints = [for name, path in each.value.folders : { sourceVolume = name, containerPath = path, readOnly = false }]
    },
  )], try(local.entrances[each.key], [])))
}

# The stack creates every service empty. CloudPilot's runner starts each release itself: first the
# release commands (migrations) as one-off tasks, then a rolling update. That is why the revision,
# the task count and the container behind the balancer are not managed here: ECS refuses a container
# that the running revision does not have.
resource "aws_ecs_service" "this" {
  for_each        = local.running
  name            = "${var.name_prefix}-${each.key}"
  cluster         = aws_ecs_cluster.this.id
  task_definition = aws_ecs_task_definition.this[each.key].arn
  desired_count   = 0
  launch_type     = "FARGATE"
  # Spring's example needs 85 seconds to start on a quarter of a processor. Whoever is ready sooner is
  # used sooner; this is only how long ECS waits before it takes silence for a failure
  health_check_grace_period_seconds  = each.value.port == null || !each.value.balanced ? null : 180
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
    assign_public_ip = var.public_ip # no NAT gateway (ADR-024); the security group admits only the edge
  }

  # The others say "http://cart:3005" as they do in Compose. A small proxy beside each container
  # answers for that name, finds a healthy copy and tries another when one is gone.
  dynamic "service_connect_configuration" {
    for_each = var.names ? [each.value] : []
    content {
      enabled   = true
      namespace = aws_service_discovery_http_namespace.this[0].arn

      dynamic "service" {
        for_each = service_connect_configuration.value.seen_as == null ? {} : service_connect_configuration.value.ports
        content {
          port_name      = "p${service.value}"
          discovery_name = "${each.key}-${service.key}"

          client_alias {
            dns_name = service_connect_configuration.value.seen_as
            port     = tonumber(service.key)
          }
        }
      }
    }
  }

  dynamic "load_balancer" {
    for_each = each.value.port == null || !each.value.balanced ? [] : [each.value.port]
    content {
      target_group_arn = var.target_group_arns[each.key]
      container_name   = contains(keys(local.entered), each.key) ? "entrance" : "app"
      container_port   = contains(keys(local.entered), each.key) ? var.entrance_port : load_balancer.value
    }
  }

  lifecycle {
    ignore_changes = [task_definition, desired_count, load_balancer]
  }

  depends_on = [aws_iam_role_policy_attachment.execution]
}
