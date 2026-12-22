output "url" {
  description = "Address of the application."
  value       = module.edge.url
}

output "health_url" {
  description = "Checked after every release; works before the customer's DNS record exists."
  value       = "https://${module.edge.cloudfront_domain}${var.health_path}"
}

output "cloudfront_domain" {
  description = "Target of the customer's DNS record."
  value       = module.edge.cloudfront_domain
}

output "distribution_id" {
  description = "CloudFront distribution."
  value       = module.edge.distribution_id
}

output "target_group_arn" {
  description = "Target group with the health of every task."
  value       = module.edge.target_group_arn
}

output "cluster_name" {
  description = "ECS cluster."
  value       = module.service.cluster_name
}

output "service_name" {
  description = "ECS service."
  value       = module.service.service_name
}

output "task_definition_arn" {
  description = "Revision this plan created."
  value       = module.service.task_definition_arn
}

output "task_family" {
  description = "Family of every revision."
  value       = module.service.task_family
}

output "log_group" {
  description = "Log group of the application."
  value       = module.service.log_group
}

output "subnet_ids" {
  description = "Subnets for one-off tasks such as migrations."
  value       = module.network.public_subnet_ids
}

output "task_security_group_id" {
  description = "Security group for one-off tasks."
  value       = module.network.task_security_group_id
}

output "database_identifier" {
  description = "RDS instance, or null."
  value       = one(module.database[*].identifier)
}
