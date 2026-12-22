locals {
  engines = {
    postgres = { port = 5432, scheme = "postgresql", family = "postgres${split(".", var.engine_version)[0]}" }
    mysql    = { port = 3306, scheme = "mysql", family = "mysql${var.engine_version}" }
  }
  engine = local.engines[var.engine]
  # PostgreSQL 15 and later refuse plain connections by default, which breaks drivers that do not
  # ask for TLS by themselves. Clients that do ask for it still get it.
  tls_parameter = var.engine == "postgres" ? "rds.force_ssl" : "require_secure_transport"
}

resource "random_password" "this" {
  length  = 32
  special = false # the password goes into a URL
}

resource "random_id" "final_snapshot" {
  byte_length = 4
}

resource "aws_db_subnet_group" "this" {
  name       = "${var.name_prefix}-db"
  subnet_ids = var.subnet_ids
}

resource "aws_db_parameter_group" "this" {
  name   = "${var.name_prefix}-db"
  family = local.engine.family

  parameter {
    name  = local.tls_parameter
    value = var.require_tls ? "1" : "0"
  }
}

# Backups, the standby and the final snapshot follow the environment's settings and are listed in
# the plan the customer approves. No log export: RDS creates that log group itself, outside the
# state, and it would outlive destroy.
resource "aws_db_instance" "this" { # nosemgrep: terraform.aws.security.aws-rds-backup-no-retention.aws-rds-backup-no-retention, terraform.aws.security.aws-db-instance-no-logging.aws-db-instance-no-logging
  identifier                 = "${var.name_prefix}-db"
  engine                     = var.engine
  engine_version             = var.engine_version
  instance_class             = var.instance_class
  allocated_storage          = var.storage_gb
  max_allocated_storage      = var.max_storage_gb
  storage_type               = "gp3"
  storage_encrypted          = true
  db_name                    = "app"
  username                   = "appuser"
  password                   = random_password.this.result
  port                       = local.engine.port
  db_subnet_group_name       = aws_db_subnet_group.this.name
  parameter_group_name       = aws_db_parameter_group.this.name
  vpc_security_group_ids     = [var.security_group_id]
  publicly_accessible        = false
  multi_az                   = var.multi_az
  backup_retention_period    = var.backup_days
  copy_tags_to_snapshot      = true
  skip_final_snapshot        = !var.final_snapshot
  final_snapshot_identifier  = var.final_snapshot ? "${var.name_prefix}-final-${random_id.final_snapshot.hex}" : null
  deletion_protection        = false # CloudPilot protects the environment itself
  delete_automated_backups   = true
  apply_immediately          = true
  auto_minor_version_upgrade = true
}

resource "aws_secretsmanager_secret" "this" {
  name                    = "cloudpilot/${var.environment_id}/db"
  description             = "Database connection of a CloudPilot environment"
  recovery_window_in_days = 0 # deleted with the environment
}

resource "aws_secretsmanager_secret_version" "this" {
  secret_id = aws_secretsmanager_secret.this.id
  secret_string = jsonencode({
    DATABASE_URL = "${local.engine.scheme}://${aws_db_instance.this.username}:${random_password.this.result}@${aws_db_instance.this.address}:${aws_db_instance.this.port}/${aws_db_instance.this.db_name}"
    DB_PASSWORD  = random_password.this.result
  })
}
