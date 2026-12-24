locals {
  running = length(var.services) > 0
  # In an application of many containers only those that visitors reach stand behind the balancer.
  listening = { for name, service in var.services : name => service if service.port != null && !service.job && (!service.wired || service.path != null) }
  wired     = { for name, service in var.services : name => service if service.wired }
  public    = { for name, service in local.listening : name => service if service.path != null }
  # of the small proxy in front of each public container, which tells it that visitors use HTTPS
  entrance_port = 41080
  folders       = distinct(flatten([for service in values(var.services) : keys(service.folders)]))
  # The same port as long as the name stays, whatever services are added or removed around it.
  first_port = 10000
  last_port  = 14095
  listeners = {
    for name in keys(local.listening) : name => var.inside == null ? local.first_port + parseint(substr(md5(name), 0, 3), 16) : var.inside.doors[name].port
  }
  # Ways in from CloudFront for environments that may live in this network. Making one takes minutes,
  # so they are made while this environment waits for its own anyway. They cost nothing.
  first_door = 14100
  doors      = length(local.listening) == 0 ? {} : { for number in range(var.doors) : tostring(number) => local.first_door + number }
  # How each service reaches the others: API_URL=http://<load balancer>:<port>
  addresses = {
    for name, port in local.listeners :
    "${upper(replace(name, "-", "_"))}_URL" => "http://${one(module.balancer[*].dns_name)}:${port}"
  }
  # What {{NAME}} in a variable of the customer stands for. Their values are data: nothing in them
  # is ever read as code.
  facts = merge(
    { APP_URL = module.edge.url, APP_HOST = trimprefix(module.edge.url, "https://"), REGION = var.region },
    one(module.database[*].environment),
    one(module.cache[*].environment),
    { for name, address in module.address : "URL_${upper(replace(name, "-", "_"))}" => address.url },
    { for name in keys(var.buckets) : "BUCKET_${upper(replace(name, "-", "_"))}" => module.buckets[0].names[name] },
    { for name in keys(var.buckets) : "BUCKET_${upper(replace(name, "-", "_"))}_URL" => "${module.edge.url}/_files/${name}" },
  )
  secret_facts = toset(["{{DB_PASSWORD}}", "{{DATABASE_URL}}"])
  # No try() around what a module gives back: while any part of it is known only after the apply,
  # try() makes all of it unknown, and nothing can be counted from it any more.
  shared = merge(
    { APP_URL = module.edge.url },
    one(module.database[*].environment),
    one(module.cache[*].environment),
    length(local.listening) > 1 || (length(var.services) > 1 && length(local.listening) > 0) ? local.addresses : {},
    module.own.filled,
  )
}

module "own" {
  source = "../../modules/texts"
  texts  = { for name, value in var.environment : name => value if !(var.database != null && contains(local.secret_facts, value)) }
  facts  = local.facts
}

module "network" {
  source = "../../modules/network"
  count  = local.running ? 1 : 0

  name_prefix    = var.name_prefix
  service_ports  = distinct(concat(values(local.listening)[*].port, length(local.public) > 0 ? [local.entrance_port] : []))
  listener_ports = { from = local.first_port, to = local.last_port }
  database_port  = var.database == null ? null : { postgres = 5432, mysql = 3306 }[var.database.engine]
  cache_port     = var.cache == null ? null : 6379
  egress_ports   = var.egress_ports

  door_ports = length(local.doors) == 0 ? null : { from = local.first_door, to = local.first_door + 99 }
  inside = var.inside == null ? null : {
    vpc_id                     = var.inside.vpc_id
    private_subnet_ids         = var.inside.private_subnet_ids
    task_subnet_ids            = var.inside.task_subnet_ids
    task_public_ip             = var.inside.task_public_ip
    balancer_security_group_id = var.inside.balancer.security_group_id
  }
  guest_ports = var.inside == null ? [] : values(local.listeners)

  one_way_out         = var.one_way_out
  speak_to_each_other = length(local.wired) > 0
  folders             = length(local.folders) > 0
}

module "balancer" {
  source = "../../modules/balancer"
  count  = length(local.listening) > 0 ? 1 : 0

  name_prefix        = var.name_prefix
  vpc_id             = module.network[0].vpc_id
  subnet_ids         = module.network[0].private_subnet_ids
  security_group_ids = compact([module.network[0].edge_security_group_id, module.network[0].guests_security_group_id])
  shared             = var.inside == null ? null : { arn = var.inside.balancer.arn, dns_name = var.inside.balancer.dns_name }
  services = {
    for name, service in local.listening : name => {
      port          = service.port
      listener_port = local.listeners[name]
      health_path   = service.health_path
      health_known  = service.health_known
      public        = contains(keys(local.public), name)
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
    } if service.path != null && !service.own_address
  }
  buckets = { for name, bucket in var.buckets : name => module.buckets[0].domains[name] if bucket.public }
  site = var.site == null ? null : {
    bucket_domain = "${var.site.bucket}.s3.${var.region}.amazonaws.com"
    release       = var.site.release
    spa           = var.site.spa
  }
  allowed_cidrs = var.allowed_cidrs
  domain        = var.domain
  doors         = local.given_doors
}

locals {
  given_doors = var.inside == null ? {} : { for name, door in var.inside.doors : name => door.vpc_origin_id }
}

resource "aws_cloudfront_vpc_origin" "door" {
  for_each = local.doors

  vpc_origin_endpoint_config {
    name                   = "${var.name_prefix}-door-${each.key}"
    arn                    = module.balancer[0].arn
    http_port              = each.value
    https_port             = 443
    origin_protocol_policy = "http-only"

    origin_ssl_protocols {
      items    = ["TLSv1.2"]
      quantity = 1
    }
  }
}

# A second front has no path in front of it: many applications only work at the root of an address.
module "address" {
  source   = "../../modules/edge"
  for_each = { for name, service in local.listening : name => service if service.own_address }

  name_prefix   = var.name_prefix
  load_balancer = one([for balancer in module.balancer : { arn = balancer.arn, dns_name = balancer.dns_name }])
  services      = { (each.key) = { listener_port = local.listeners[each.key], path = "/", strip_path = false } }
  doors         = local.given_doors
  allowed_cidrs = var.allowed_cidrs
}

module "buckets" {
  source = "../../modules/buckets"
  count  = length(var.buckets) > 0 ? 1 : 0

  name_prefix     = var.name_prefix
  buckets         = var.buckets
  allowed_origins = ["*"] # a page may send files only to an address that the application signed for it
}

resource "aws_s3_bucket_policy" "read_by_cloudfront" {
  for_each = { for name, bucket in var.buckets : name => bucket if bucket.public }
  bucket   = module.buckets[0].names[each.key]
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "cloudfront.amazonaws.com" }
      Action    = "s3:GetObject"
      Resource  = "${module.buckets[0].arns[each.key]}/*"
      Condition = { StringEquals = { "AWS:SourceArn" = module.edge.distribution_arn } }
    }]
  })
}

module "folders" {
  source = "../../modules/folders"
  count  = length(local.folders) > 0 ? 1 : 0

  name_prefix       = var.name_prefix
  folders           = local.folders
  subnet_ids        = module.network[0].private_subnet_ids
  security_group_id = module.network[0].folders_security_group_id
  backups           = var.keep_folders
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

# ───────────── the environment of each container of a larger application
locals {
  texts = merge([
    for name, service in local.wired : { for key, text in service.environment : "${name}/${key}" => text }
  ]...)
  # What nobody may read stands in no task definition: such a text goes to a secret as a whole, and
  # the container gets it from there.
  hidden_facts = merge(
    var.database == null ? {} : { DB_PASSWORD = one(module.database[*].password) },
    { for name in var.random_secrets : "RANDOM_${name}" => random_password.shared[name].result },
  )
  hidden_names = concat(var.database == null ? [] : ["DB_PASSWORD"], [for name in var.random_secrets : "RANDOM_${name}"])
  hidden       = { for id, text in local.texts : id => text if anytrue([for name in local.hidden_names : strcontains(text, "{{${name}}}")]) }
  open         = { for id, text in local.texts : id => text if !contains(keys(local.hidden), id) }
  # a random text for a container alone is a whole secret as well
  wiring = length(local.hidden) > 0
}

resource "random_password" "shared" {
  for_each = toset(var.random_secrets)
  length   = 40
  special  = false # they go into addresses
}

module "open_texts" {
  source = "../../modules/texts"
  texts  = local.open
  facts  = local.facts
}

module "hidden_texts" {
  source = "../../modules/texts"
  texts  = local.hidden
  facts  = merge(local.facts, local.hidden_facts)
}

resource "aws_secretsmanager_secret" "wiring" {
  count                   = local.wiring ? 1 : 0
  name                    = "cloudpilot/${var.environment_id}/wiring"
  description             = "Addresses with passwords that a CloudPilot environment put together"
  recovery_window_in_days = 0 # made again with the environment
}

resource "aws_secretsmanager_secret_version" "wiring" {
  count         = local.wiring ? 1 : 0
  secret_id     = aws_secretsmanager_secret.wiring[0].id
  secret_string = jsonencode({ for id, text in module.hidden_texts.filled : replace(id, "/", "__") => text })
}

locals {
  urls = { for name, address in module.address : name => address.url }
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
      environment = service.wired ? { for key in keys(service.environment) : key => module.open_texts.filled["${name}/${key}"] if contains(keys(local.open), "${name}/${key}") } : service.environment

      wired          = service.wired
      balanced       = contains(keys(local.listening), name)
      public         = contains(keys(local.public), name)
      host           = trimprefix(lookup(local.urls, name, module.edge.url), "https://")
      job            = service.job
      seen_as        = service.seen_as
      ports          = service.ports
      entrypoint     = service.entrypoint
      health_command = service.health_command
      folders        = service.folders
      buckets        = [for bucket in keys(var.buckets) : module.buckets[0].arns[bucket] if anytrue([for text in values(service.environment) : strcontains(text, "{{BUCKET_${upper(replace(bucket, "-", "_"))}}}")])]
      # pinned to a version, so that a release always starts with the values it was made with
      secrets = merge(
        { for key in keys(service.environment) : key => "${one(aws_secretsmanager_secret_version.wiring[*].arn)}:${name}__${key}::${one(aws_secretsmanager_secret_version.wiring[*].version_id)}" if contains(keys(local.hidden), "${name}/${key}") },
        { for key, own in service.secrets : key => "${var.app_secret.arn}:${own}::${var.app_secret.version_id}" },
      )
    }
  }
  entrance_port     = local.entrance_port
  subnet_ids        = module.network[0].task_subnet_ids
  public_ip         = module.network[0].task_public_ip
  names             = length(local.wired) > 0
  file_system       = one([for folders in module.folders : { id = folders.file_system_id, access_points = folders.access_points }])
  more_secrets      = local.wiring
  wiring_secret_arn = one(aws_secretsmanager_secret.wiring[*].arn)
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
    [for name in [for name, service in var.services : name if !service.job] : {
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
