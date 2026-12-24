output "cluster_name" {
  description = "ECS cluster."
  value       = aws_ecs_cluster.this.name
}

output "log_group" {
  description = "Log group of every service."
  value       = aws_cloudwatch_log_group.this.name
}

output "services" {
  description = "What the runner needs to roll out each service."
  value = {
    for name, service in aws_ecs_service.this : name => {
      service_name        = service.name
      task_definition_arn = aws_ecs_task_definition.this[name].arn
      task_family         = aws_ecs_task_definition.this[name].family
      autoscaled          = contains(keys(local.scaled), name)
      min_tasks           = var.services[name].min_tasks
      max_tasks           = var.services[name].max_tasks
    }
  }
}

output "secret_names" {
  description = "Variables whose values the containers get from Secrets Manager."
  value       = local.secrets[*].name
}
