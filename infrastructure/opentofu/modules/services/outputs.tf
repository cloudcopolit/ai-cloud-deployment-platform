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
      reads_secrets       = length(local.secrets_of[name]) > 0
      keeps_files         = length(var.services[name].folders) > 0
    }
  }
}

output "jobs" {
  description = "Tasks that the runner starts before a release: a migration, a seed."
  value = {
    for name, service in var.services : name => {
      task_definition_arn = aws_ecs_task_definition.this[name].arn
      task_family         = aws_ecs_task_definition.this[name].family
    } if service.job
  }
}

output "secret_names" {
  description = "Variables whose values the containers get from Secrets Manager."
  value       = local.secrets[*].name
}

output "definitions" {
  description = "Container definitions, for the tests of the stack."
  value       = { for name, task in aws_ecs_task_definition.this : name => task.container_definitions }
}
