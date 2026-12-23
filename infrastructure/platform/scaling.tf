# The site and the API follow their processors. Workers and runners follow the jobs that are open
# now, told once a minute by the workers (backend/app/jobs/watch.py): jobs for each process that is
# there. A runner works on one job, so half a job each keeps as many free as are busy.

locals {
  scaled   = { for name, size in local.sizes : name => size if size.max_tasks > size.min_tasks }
  by_cpu   = setintersection(keys(local.scaled), ["frontend", "api"])
  by_jobs  = setintersection(keys(local.scaled), ["worker", "runner"])
  per_task = { worker = 1, runner = 0.5 }
}

resource "aws_appautoscaling_target" "this" {
  for_each           = local.scaled
  service_namespace  = "ecs"
  scalable_dimension = "ecs:service:DesiredCount"
  resource_id        = "service/${aws_ecs_cluster.this.name}/${aws_ecs_service.this[each.key].name}"
  min_capacity       = each.value.min_tasks
  max_capacity       = each.value.max_tasks
}

resource "aws_appautoscaling_policy" "cpu" {
  for_each           = local.by_cpu
  name               = "${local.name}-${each.value}-cpu"
  policy_type        = "TargetTrackingScaling"
  service_namespace  = aws_appautoscaling_target.this[each.value].service_namespace
  scalable_dimension = aws_appautoscaling_target.this[each.value].scalable_dimension
  resource_id        = aws_appautoscaling_target.this[each.value].resource_id

  target_tracking_scaling_policy_configuration {
    target_value       = 60
    scale_out_cooldown = 60
    scale_in_cooldown  = 300

    predefined_metric_specification {
      predefined_metric_type = "ECSServiceAverageCPUUtilization"
    }
  }
}

resource "aws_appautoscaling_policy" "jobs" {
  for_each           = local.by_jobs
  name               = "${local.name}-${each.value}-jobs"
  policy_type        = "TargetTrackingScaling"
  service_namespace  = aws_appautoscaling_target.this[each.value].service_namespace
  scalable_dimension = aws_appautoscaling_target.this[each.value].scalable_dimension
  resource_id        = aws_appautoscaling_target.this[each.value].resource_id

  target_tracking_scaling_policy_configuration {
    target_value       = local.per_task[each.value]
    scale_out_cooldown = 60
    scale_in_cooldown  = 300 # a task that works protects itself, however long it takes

    customized_metric_specification {
      metrics {
        id          = "open"
        return_data = false

        metric_stat {
          stat = "Maximum"
          metric {
            namespace   = "CloudPilot"
            metric_name = "OpenJobs"
            dimensions {
              name  = "Service"
              value = each.value
            }
          }
        }
      }

      metrics {
        id          = "told"
        return_data = false

        metric_stat {
          stat = "Sum"
          metric {
            namespace   = "CloudPilot"
            metric_name = "Alive"
            dimensions {
              name  = "Service"
              value = each.value
            }
          }
        }
      }

      metrics {
        id          = "each"
        label       = "Open jobs for each task"
        expression  = "open / (told / 3)" # each says so three times a minute (backend/app/core/metrics.py)
        return_data = true
      }
    }
  }
}
