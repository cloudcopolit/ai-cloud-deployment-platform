module "database" {
  source              = "../opentofu/modules/database"
  name_prefix         = local.name
  environment_id      = "platform-${var.stage}" # part of the name of its secret
  subnet_ids          = aws_subnet.private[*].id
  security_group_id   = aws_security_group.database.id
  engine              = "postgres"
  engine_version      = "16"
  instance_class      = var.database.instance_class
  storage_gb          = var.database.storage_gb
  max_storage_gb      = var.database.max_storage_gb
  multi_az            = var.database.multi_az
  backup_days         = var.database.backup_days
  final_snapshot      = true
  require_tls         = true
  deletion_protection = true
}

# The console's own role: it cannot read variables, keys or reports (ADR-057). The release task
# creates it from this address.
resource "random_password" "console" {
  length  = 32
  special = false
}

resource "aws_secretsmanager_secret" "console_database" {
  name                    = "cloudpilot/platform-${var.stage}/console-database"
  description             = "What the operations console connects to the database with"
  recovery_window_in_days = 7
}

resource "aws_secretsmanager_secret_version" "console_database" {
  secret_id = aws_secretsmanager_secret.console_database.id
  secret_string = join("", [
    "postgresql://cloudpilot_ops:${random_password.console.result}@",
    "${module.database.environment.DB_HOST}:${module.database.environment.DB_PORT}/${module.database.environment.DB_NAME}",
  ])
}

locals {
  database_secret      = { DATABASE_URL = "${module.database.secret_arn}:DATABASE_URL::" }
  console_database_url = aws_secretsmanager_secret_version.console_database.arn

  # one secret, but each process receives only its own names
  required_secrets = {
    api = [
      "JWT_SECRET_KEY", "GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET", "GITHUB_APP_ID", "GITHUB_APP_PRIVATE_KEY",
      "GITHUB_WEBHOOK_SECRET", "ANTHROPIC_API_KEY",
    ]
    worker  = ["GITHUB_APP_ID", "GITHUB_APP_PRIVATE_KEY", "ANTHROPIC_API_KEY"]
    runner  = ["AGENT_SIGNING_KEY"] # nobody else may have it: customers' servers obey it
    ops-api = ["OPS_GITHUB_CLIENT_ID", "OPS_GITHUB_CLIENT_SECRET"]
  }
  app_secret = {
    for service, names in local.required_secrets : service => {
      for name in distinct(concat(names, lookup(var.optional_secrets, service, []))) : name => "${var.app_secret_arn}:${name}::"
    }
  }

  # connections of one process: those it keeps, and those it may open for a moment
  pool = {
    for name, size in { api = [10, 5], worker = [2, 1], runner = [2, 1], ops-api = [3, 2] } : name => {
      DATABASE_POOL_SIZE    = tostring(size[0])
      DATABASE_POOL_EXTRA   = tostring(size[1])
    }
  }
  connections = sum([for name, size in local.pool : local.sizes[name].max_tasks * sum([for value in values(size) : tonumber(value)])])
}
