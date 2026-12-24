output "vpc_id" {
  description = "The environment's VPC."
  value       = aws_vpc.this.id
}

output "task_subnet_ids" {
  description = "Subnets of the tasks."
  value       = var.one_way_out ? aws_subnet.tasks[*].id : aws_subnet.public[*].id
}

output "task_public_ip" {
  description = "Whether each task needs a public address to reach the internet."
  value       = !var.one_way_out
}

output "folders_security_group_id" {
  description = "Security group of the shared file system, or null."
  value       = one(aws_security_group.folders[*].id)
}

output "private_subnet_ids" {
  description = "Subnets of the load balancer and the database."
  value       = aws_subnet.private[*].id
}

output "edge_security_group_id" {
  description = "Security group of the load balancer."
  value       = aws_security_group.edge.id
}

output "task_security_group_id" {
  description = "Security group of the tasks."
  value       = aws_security_group.task.id
}

output "database_security_group_id" {
  description = "Security group of the database, or null."
  value       = one(aws_security_group.database[*].id)
}

output "cache_security_group_id" {
  description = "Security group of the cache, or null."
  value       = one(aws_security_group.cache[*].id)
}

output "outbound_ports" {
  description = "Ports the tasks may reach on the internet."
  value       = keys(aws_vpc_security_group_egress_rule.task_to_internet)
}
