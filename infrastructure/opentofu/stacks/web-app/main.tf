module "network" {
  source = "../../modules/network"

  name_prefix    = var.name_prefix
  container_port = var.container_port
  database_port  = var.database == null ? null : { postgres = 5432, mysql = 3306 }[var.database.engine]
  egress_ports   = var.egress_ports
}

module "edge" {
  source = "../../modules/edge"

  name_prefix       = var.name_prefix
  vpc_id            = module.network.vpc_id
  subnet_ids        = module.network.private_subnet_ids
  security_group_id = module.network.edge_security_group_id
  container_port    = var.container_port
  health_path       = var.health_path
  allowed_cidrs     = var.allowed_cidrs
  domain            = var.domain
}

module "database" {
  source = "../../modules/database"
  count  = var.database == null ? 0 : 1

  name_prefix       = var.name_prefix
  environment_id    = var.environment_id
  subnet_ids        = module.network.private_subnet_ids
  security_group_id = module.network.database_security_group_id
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

module "service" {
  source = "../../modules/service"

  name_prefix              = var.name_prefix
  environment_id           = var.environment_id
  region                   = var.region
  image                    = var.image
  container_port           = var.container_port
  cpu                      = var.cpu
  memory                   = var.memory
  min_tasks                = var.min_tasks
  max_tasks                = var.max_tasks
  subnet_ids               = module.network.public_subnet_ids
  security_group_id        = module.network.task_security_group_id
  target_group_arn         = module.edge.target_group_arn
  environment              = merge(try(module.database[0].environment, {}), var.environment)
  database_secret_arn      = try(module.database[0].secret_arn, null)
  app_secret               = var.app_secret
  log_retention_days       = var.log_retention_days
  permissions_boundary_arn = var.permissions_boundary_arn
}
