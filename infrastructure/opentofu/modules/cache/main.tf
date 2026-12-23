# Valkey, the open-source continuation of Redis: every Redis client works with it, and AWS charges
# less for it. Reachable only by the environment's tasks.

resource "aws_elasticache_subnet_group" "this" {
  name       = "${var.name_prefix}-cache"
  subnet_ids = var.subnet_ids
}

# Traffic stays inside the private network and most applications are written for redis://, so
# encryption between the task and the cache is off; the stored data is encrypted.
# trivy:ignore:AWS-0051
resource "aws_elasticache_replication_group" "this" { # nosemgrep: terraform.aws.security.aws-elasticache-replication-group-encrypted-with-cmk.aws-elasticache-replication-group-encrypted-with-cmk
  replication_group_id       = "${var.name_prefix}-cache"
  description                = "Cache of a CloudPilot environment"
  engine                     = "valkey"
  engine_version             = "8.0"
  node_type                  = var.node_type
  num_cache_clusters         = var.standby ? 2 : 1
  automatic_failover_enabled = var.standby
  multi_az_enabled           = var.standby
  port                       = 6379
  parameter_group_name       = "default.valkey8"
  subnet_group_name          = aws_elasticache_subnet_group.this.name
  security_group_ids         = [var.security_group_id]
  at_rest_encryption_enabled = true
  transit_encryption_enabled = false
  auto_minor_version_upgrade = true
  apply_immediately          = true
  snapshot_retention_limit   = 0
}
