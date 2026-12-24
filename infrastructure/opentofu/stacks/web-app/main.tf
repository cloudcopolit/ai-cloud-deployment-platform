locals {
  running   = length(var.services) > 0
  listening = { for name, service in var.services : name => service if service.port != null }
  # The same port as long as the name stays, whatever services are added or removed around it.
  first_port = 10000
  last_port  = 14095
  listeners  = { for name in keys(local.listening) : name => local.first_port + parseint(substr(md5(name), 0, 3), 16) }
  # How each service reaches the others: API_URL=http://<load balancer>:<port>
  addresses = {
    for name, port in local.listeners :
    "${upper(replace(name, "-", "_"))}_URL" => "http://${one(module.balancer[*].dns_name)}:${port}"
  }
  # What {{NAME}} in a variable of the customer stands for. Their values are data: nothing in them
  # is ever read as code.
  facts = merge(
    { APP_URL = module.edge.url, APP_HOST = trimprefix(module.edge.url, "https://") },
    one(module.database[*].environment),
    one(module.cache[*].environment),
  )
  secret_facts = toset(["{{DB_PASSWORD}}", "{{DATABASE_URL}}"])
  own = {
    for name, value in var.environment : name => join("", [
      for i, part in split("{{", value) : i == 0 ? part
      : contains(keys(local.facts), split("}}", part)[0]) && strcontains(part, "}}")
      ? "${local.facts[split("}}", part)[0]]}${join("}}", slice(split("}}", part), 1, length(split("}}", part))))}"
      : "{{${part}"
    ]) if !(var.database != null && contains(local.secret_facts, value))
  }
  # No try() around what a module gives back: while any part of it is known only after the apply,
  # try() makes all of it unknown, and nothing can be counted from it any more.
  shared = merge(
    { APP_URL = module.edge.url },
    one(module.database[*].environment),
    one(module.cache[*].environment),
    length(local.listening) > 1 || (length(var.services) > 1 && length(local.listening) > 0) ? local.addresses : {},
    local.own,
  )
}

module "network" {
  source = "../../modules/network"
  count  = local.running ? 1 : 0

  name_prefix    = var.name_prefix
  service_ports  = distinct(values(local.listening)[*].port)
  listener_ports = { from = local.first_port, to = local.last_port }
  database_port  = var.database == null ? null : { postgres = 5432, mysql = 3306 }[var.database.engine]
  cache_port     = var.cache == null ? null : 6379
  egress_ports   = var.egress_ports
}

module "balancer" {
  source = "../../modules/balancer"
  count  = length(local.listening) > 0 ? 1 : 0

  name_prefix       = var.name_prefix
  vpc_id            = module.network[0].vpc_id
  subnet_ids        = module.network[0].private_subnet_ids
  security_group_id = module.network[0].edge_security_group_id
  services = {
    for name, service in local.listening : name => {
      port          = service.port
      listener_port = local.listeners[name]
      health_path   = service.health_path
      health_known  = service.health_known
    }
  }
}

module "edge" {
  source = "../../modules/edge"

  name_prefix   = var.name_prefix
  load_balancer = one([for balancer in module.balancer : { arn = balancer.arn, dns_name = balancer.dns_name }])
  services = {
    for name, service in local.listening : name => {
      listener_port = local.listeners[name]
      path          = service.path
      strip_path    = service.strip_path
    } if service.path != null
  }
  site = var.site == null ? null : {
    bucket_domain = "${var.site.bucket}.s3.${var.region}.amazonaws.com"
    release       = var.site.release
    spa           = var.site.spa
  }
  allowed_cidrs = var.allowed_cidrs
  domain        = var.domain
}

module "database" {
  source = "../../modules/database"
  count  = var.database == null ? 0 : 1

  name_prefix       = var.name_prefix
  environment_id    = var.environment_id
  subnet_ids        = module.network[0].private_subnet_ids
  security_group_id = module.network[0].database_security_group_id
  engine            = var.database.engine
  engine_version    = var.database.engine_version
  instance_class    = var.database.instance_class
  storage_gb        = var.database.storage_gb
  max_storage_gb    = var.database.max_storage_gb
  multi_az          = var.database.multi_az
  backup_days       = var.database.backup_days
  final_snapshot    = var.database.final_snapshot
  require_tls       = var.database.require_tls
}

module "cache" {
  source = "../../modules/cache"
  count  = var.cache == null ? 0 : 1

  name_prefix       = var.name_prefix
  subnet_ids        = module.network[0].private_subnet_ids
  security_group_id = module.network[0].cache_security_group_id
  node_type         = var.cache.node_type
  standby           = var.cache.standby
}

module "services" {
  source = "../../modules/services"
  count  = local.running ? 1 : 0

  name_prefix    = var.name_prefix
  environment_id = var.environment_id
  region         = var.region
  services = {
    for name, service in var.services : name => {
      image       = service.image
      port        = service.port
      command     = service.command
      cpu         = service.cpu
      memory      = service.memory
      min_tasks   = service.min_tasks
      max_tasks   = service.max_tasks
      environment = service.environment
    }
  }
  subnet_ids        = module.network[0].public_subnet_ids
  security_group_id = module.network[0].task_security_group_id
  target_group_arns = one(module.balancer[*].target_group_arns)
  environment       = local.shared
  database_secret   = one([for database in module.database : { arn = database.secret_arn }])
  database_aliases = {
    for name, value in var.environment : name => trim(value, "{}")
    if var.database != null && contains(local.secret_facts, value)
  }
  app_secret               = var.app_secret
  log_retention_days       = var.log_retention_days
  permissions_boundary_arn = var.permissions_boundary_arn
}

# ───────────── alarms, when the customer wants them
locals {
  limits = var.alarms == null ? { cpu_percent = 0, memory_percent = 0, errors_percent = 0 } : var.alarms
  watched = { for name, alarm in merge(concat(
    [for name in keys(var.services) : {
      for kind, metric in { cpu = "CPUUtilization", memory = "MemoryUtilization" } : "${kind}-${name}" => {
        namespace               = "AWS/ECS"
        metric                  = metric
        dimensions              = { ClusterName = module.services[0].cluster_name, ServiceName = module.services[0].services[name].service_name }
        threshold               = local.limits["${kind}_percent"]
        period                  = 60
        periods                 = 10
        needed                  = 8
      }
    }],
    [for database in module.database : {
      cpu-database = {
        namespace  = "AWS/RDS"
        metric     = "CPUUtilization"
        dimensions = { DBInstanceIdentifier = database.identifier }
        threshold  = local.limits.cpu_percent
      }
      # RDS adds storage by itself when 10% are left; below 5% that did not help
      storage-database = {
        namespace  = "AWS/RDS"
        metric     = "FreeStorageSpace"
        dimensions = { DBInstanceIdentifier = database.identifier }
        threshold  = var.database.storage_gb * 1024 * 1024 * 1024 * (var.database.max_storage_gb > var.database.storage_gb ? 0.05 : 0.1)
        below      = true
        periods    = 2
        needed     = 2
      }
    }],
    [for cache in module.cache : {
      memory-cache = {
        namespace  = "AWS/ElastiCache"
        metric     = "DatabaseMemoryUsagePercentage"
        dimensions = { CacheClusterId = "${var.name_prefix}-cache-001" }
        threshold  = local.limits.memory_percent
      }
    }],
  )...) : name => alarm if var.alarms != null }
  error_rate = var.alarms == null ? null : { distribution_id = module.edge.distribution_id, percent = local.limits.errors_percent }
  # one topic, where the application and CloudFront's numbers are in the same region
  at_the_edge = var.region == "us-east-1"
}

module "alarms" {
  source = "../../modules/alarms"
  count  = length(local.watched) > 0 || (var.alarms != null && local.at_the_edge) ? 1 : 0

  name_prefix = var.name_prefix
  endpoint    = var.alarms.endpoint
  alarms      = local.watched
  error_rate  = local.at_the_edge ? local.error_rate : null
}

module "edge_alarms" {
  source    = "../../modules/alarms"
  count     = var.alarms != null && !local.at_the_edge ? 1 : 0
  providers = { aws = aws.edge }

  name_prefix = var.name_prefix
  endpoint    = var.alarms.endpoint
  error_rate  = local.error_rate
}
