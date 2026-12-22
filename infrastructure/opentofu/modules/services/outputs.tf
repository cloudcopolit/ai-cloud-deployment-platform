output "cluster_name" {
  description = "ECS cluster."
  value       = aws_ecs_cluster.this.name
}

output "service_name" {
  description = "ECS service."
  value       = aws_ecs_service.app.name
}

output "task_definition_arn" {
  description = "Revision this plan created; the runner rolls it out."
  value       = aws_ecs_task_definition.app.arn
}

output "task_family" {
  description = "Family of every revision."
  value       = aws_ecs_task_definition.app.family
}

output "log_group" {
  description = "Log group of the application."
  value       = aws_cloudwatch_log_group.app.name
}

output "autoscaled" {
  description = "Whether the number of tasks follows the load."
  value       = length(aws_appautoscaling_target.app) > 0
}
