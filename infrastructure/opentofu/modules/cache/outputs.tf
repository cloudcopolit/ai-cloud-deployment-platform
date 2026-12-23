output "environment" {
  description = "Plain variables of the application."
  value = {
    REDIS_URL  = "redis://${aws_elasticache_replication_group.this.primary_endpoint_address}:6379/0"
    REDIS_HOST = aws_elasticache_replication_group.this.primary_endpoint_address
    REDIS_PORT = "6379"
  }
}
