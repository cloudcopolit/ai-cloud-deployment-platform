# Between min_tasks and max_tasks by CPU and memory. The same number twice means a fixed size.
locals {
  scaled  = { for name, service in local.running : name => service if service.max_tasks > service.min_tasks }
  metrics = { cpu = "ECSServiceAverageCPUUtilization", memory = "ECSServiceAverageMemoryUtilization" }
  policies = merge([
    for name in keys(local.scaled) : { for metric in keys(local.metrics) : "${name}/${metric}" => { service = name, metric = metric } }
  ]...)
}

resource "aws_appautoscaling_target" "this" {
  for_each           = local.scaled
  service_namespace  = "ecs"
  scalable_dimension = "ecs:service:DesiredCount"
  resource_id        = "service/${aws_ecs_cluster.this.name}/${aws_ecs_service.this[each.key].name}"
  min_capacity       = each.value.min_tasks
  max_capacity       = each.value.max_tasks

  # outside of the environment's working hours CloudPilot's runner suspends it
  lifecycle {
    ignore_changes = [suspended_state]
  }
}

resource "aws_appautoscaling_policy" "this" {
  for_each           = local.policies
  name               = "${var.name_prefix}-${each.value.service}-${each.value.metric}"
  policy_type        = "TargetTrackingScaling"
  service_namespace  = aws_appautoscaling_target.this[each.value.service].service_namespace
  scalable_dimension = aws_appautoscaling_target.this[each.value.service].scalable_dimension
  resource_id        = aws_appautoscaling_target.this[each.value.service].resource_id

  target_tracking_scaling_policy_configuration {
    target_value       = each.value.metric == "cpu" ? 60 : 75
    scale_out_cooldown = 60
    scale_in_cooldown  = 300

    predefined_metric_specification {
      predefined_metric_type = local.metrics[each.value.metric]
    }
  }
}
