# What runs, in one table. Everything else is derived from it.

locals {
  name = "cloudpilot-${var.stage}"

  # The console and the proxy have no reason to grow. A runner does one job and ends, so the
  # smallest number is also how many wait for the next job (scaling.tf).
  default_sizes = {
    frontend = { cpu = 256, memory = 512, min_tasks = 2, max_tasks = 6 }
    api      = { cpu = 512, memory = 1024, min_tasks = 2, max_tasks = 6 }
    worker   = { cpu = 512, memory = 1024, min_tasks = 1, max_tasks = 8 }
    runner   = { cpu = 512, memory = 2048, min_tasks = 2, max_tasks = 15 }
    ops      = { cpu = 256, memory = 512, min_tasks = 1, max_tasks = 1 }
    ops-api  = { cpu = 256, memory = 512, min_tasks = 1, max_tasks = 1 }
    proxy    = { cpu = 256, memory = 512, min_tasks = 1, max_tasks = 1 }
  }
  sizes = {
    for name, size in local.default_sizes : name => {
      for key, value in size : key => try(coalesce(var.sizes[name][key]), value)
    }
  }

  # behind the balancer; the first three listeners are for CloudFront
  listeners = { frontend = 8001, api = 8002, ops = 8003, ops-api = 8004, proxy = 8005 }
  ports = {
    frontend = { port = 3000, health_path = "/robots.txt" }
    api      = { port = 8000, health_path = "/health/db" }
    ops      = { port = 3000, health_path = "/login" }
    ops-api  = { port = 8000, health_path = "/health/db" }
    proxy    = { port = 3128, health_path = null } # an open port is enough
  }
  internal = { for name in ["api", "ops-api", "proxy"] : name => "http://${module.balancer.dns_name}:${local.listeners[name]}" }

  site_url = module.site.url
  ops_url  = module.ops_site.url

  # the settings every process of the backend reads; the ones it does not use say so
  backend = merge({
    ENVIRONMENT           = "production"
    METRICS_ENABLED       = "true"
    RUN_MIGRATIONS        = "false"
    WAIT_FOR_MIGRATIONS   = "true"
    FRONTEND_URL          = local.site_url
    API_URL               = "${local.site_url}/api"
    GITHUB_REDIRECT_URI   = "${local.site_url}/api/auth/github/callback"
    TRUSTED_PROXIES       = aws_vpc.this.cidr_block
    PLATFORM_EGRESS_CIDRS = "${aws_eip.outgoing.public_ip}/32"
    CLOUDPILOT_AWS_REGION = var.region
    }, length(var.server_keys) == 0 ? {} : {
    AGENT_SIGNING_PUBLIC_KEY = data.aws_kms_public_key.servers[0].public_key
  })
  no_sign_in = {
    GITHUB_CLIENT_ID     = "not-used"
    GITHUB_CLIENT_SECRET = "not-used"
  }
  works_in_aws = { CLOUDPILOT_AWS_ROLE_ARN = aws_iam_role.platform.arn }

  services = {
    frontend = {
      image       = var.images.frontend
      command     = null
      read_only   = false # keeps pages it has rendered
      environment = { API_INTERNAL_URL = local.internal["api"] }
      secrets     = {}
    }
    api = {
      image       = var.images.api
      command     = null
      read_only   = true
      environment = merge(local.backend, var.settings, local.works_in_aws, local.pool["api"])
      secrets     = merge(local.database_secret, local.app_secret["api"])
    }
    worker = {
      image       = var.images.api
      command     = ["python", "-m", "app.jobs.worker"]
      read_only   = true
      environment = merge(local.backend, local.no_sign_in, var.settings, local.pool["worker"])
      secrets     = merge(local.database_secret, local.app_secret["worker"])
    }
    runner = {
      image     = var.images.runner
      command   = null
      read_only = true
      environment = merge(local.backend, local.no_sign_in, var.settings, local.works_in_aws, local.pool["runner"], {
        HTTPS_PROXY = local.internal["proxy"]
        HTTP_PROXY  = local.internal["proxy"]
        NO_PROXY    = "169.254.170.2,localhost,127.0.0.1" # the task's own identity
        },
        var.seals_bucket == null ? {} : { SEALS_BUCKET = var.seals_bucket },
        length(var.server_keys) == 0 ? {} : { AGENT_SIGNING_KEY = join(",", var.server_keys) },
      )
      secrets = merge(local.database_secret, local.app_secret["runner"])
    }
    ops = {
      image       = var.images.ops
      command     = null
      read_only   = false
      environment = { OPS_API_INTERNAL_URL = local.internal["ops-api"] }
      secrets     = {}
    }
    ops-api = {
      image     = var.images.api
      command   = ["uvicorn", "app.ops.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
      read_only = true
      environment = merge(local.backend, local.no_sign_in, var.settings, local.pool["ops-api"], {
        OPS_URL        = local.ops_url
        OPS_GITHUB_ORG = var.staff_github_org
      })
      secrets = merge({ DATABASE_URL = local.console_database_url }, local.app_secret["ops-api"])
    }
    proxy = {
      image       = var.images.proxy
      command     = null
      read_only   = false
      environment = {}
      secrets     = {}
    }
    # prepares the database of a new version (backend/app/db/release.py); the workflow runs it once
    # for each release while the new tasks wait for it
    release = {
      image       = var.images.api
      command     = ["python", "-m", "app.db.release"]
      read_only   = true
      environment = merge(local.backend, local.no_sign_in, { WAIT_FOR_MIGRATIONS = "false" })
      secrets     = merge(local.database_secret, { OPS_DATABASE_URL = local.console_database_url })
    }
  }
  running      = toset(keys(local.default_sizes))
  all_services = setunion(local.running, ["release"])
}

resource "aws_ecs_cluster" "this" {
  name = local.name
}

resource "aws_cloudwatch_log_group" "this" {
  for_each          = local.all_services
  name              = "/cloudpilot/${var.stage}/${each.value}"
  retention_in_days = 30
}

resource "aws_ecs_task_definition" "this" {
  for_each                 = local.services
  family                   = "${local.name}-${each.key}"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = try(local.sizes[each.key].cpu, 512)
  memory                   = try(local.sizes[each.key].memory, 1024)
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = try(aws_iam_role.task[each.key].arn, null) # most need no identity in AWS

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  dynamic "volume" {
    for_each = each.value.read_only ? ["tmp"] : []
    content {
      name = volume.value
    }
  }

  container_definitions = jsonencode([merge(
    {
      name                   = "app"
      image                  = each.value.image
      essential              = true
      readonlyRootFilesystem = each.value.read_only
      stopTimeout            = 120 # finish the request or the step
      portMappings           = [for port in try([local.ports[each.key].port], []) : { containerPort = port, protocol = "tcp" }]
      environment            = [for name, value in each.value.environment : { name = name, value = value } if !contains(keys(each.value.secrets), name)]
      secrets                = [for name, from in each.value.secrets : { name = name, valueFrom = from }]
      mountPoints            = each.value.read_only ? [{ sourceVolume = "tmp", containerPath = "/tmp" }] : []
      linuxParameters        = { initProcessEnabled = true }
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-group         = aws_cloudwatch_log_group.this[each.key].name
          awslogs-region        = var.region
          awslogs-stream-prefix = "task"
        }
      }
    },
    each.value.command == null ? {} : { command = each.value.command },
  )])
}

resource "aws_ecs_service" "this" {
  for_each                           = local.running
  name                               = each.value
  cluster                            = aws_ecs_cluster.this.id
  task_definition                    = aws_ecs_task_definition.this[each.value].arn
  desired_count                      = local.sizes[each.value].min_tasks
  launch_type                        = "FARGATE"
  deployment_minimum_healthy_percent = 100
  deployment_maximum_percent         = 200
  propagate_tags                     = "SERVICE"
  wait_for_steady_state              = false # they wait for the release task, which runs after this

  # long enough for the release task to change the tables first
  health_check_grace_period_seconds = contains(keys(local.ports), each.value) ? 900 : null

  # a version that never becomes healthy is replaced by the one before
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  network_configuration {
    subnets          = aws_subnet.private[*].id
    security_groups  = [aws_security_group.service[each.value].id]
    assign_public_ip = false
  }

  dynamic "load_balancer" {
    for_each = try([local.ports[each.value].port], [])
    content {
      target_group_arn = module.balancer.target_group_arns[each.value]
      container_name   = "app"
      container_port   = load_balancer.value
    }
  }

  lifecycle {
    ignore_changes = [desired_count] # follows the load
  }

  depends_on = [aws_iam_role_policy.execution, aws_vpc_endpoint.start]
}
