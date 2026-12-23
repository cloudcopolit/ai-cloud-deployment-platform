# What wakes somebody up. The numbers come from the processes themselves (backend/app/core/metrics.py)
# and from AWS. Objectives: project_context/25-scaling-platform-and-apps.md, A.3.

# The messages name an alarm and a number. CloudWatch cannot write to a topic that is encrypted with
# AWS's own key, and a key of our own would cost more than it protects.
# trivy:ignore:AWS-0095
resource "aws_sns_topic" "alarms" {
  name = "${local.name}-alarms"
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alarms.arn
  protocol  = "email"
  endpoint  = var.alarm_email
}

locals {
  database = { DBInstanceIdentifier = module.database.identifier }

  # silence is an answer too: every process says that it is there
  silent = {
    for service in ["api", "worker", "runner", "ops-api"] : "${service}-silent" => {
      text = "No process of ${service} has said anything for five minutes.", namespace = "CloudPilot", metric = "Alive"
      by   = { Service = service }, stat = "Sum", below = 1, minutes = 5, missing = "breaching"
    }
  }
  waiting = merge([
    for queue in ["Analyses", "Deployments", "Deliveries"] : {
      "${lower(queue)}-wait" = {
        text = "${queue} wait longer than two minutes for one of our processes.", namespace = "CloudPilot", metric = "OldestWaiting"
        by   = { Queue = queue }, stat = "Maximum", above = 120, minutes = 5
      }
      "${lower(queue)}-stuck" = {
        text = "${queue} belong to a process that no longer answers.", namespace = "CloudPilot", metric = "Stuck"
        by   = { Queue = queue }, stat = "Maximum", above = 0, minutes = 10
      }
    }
  ]...)
  single = merge(local.silent, local.waiting, {
    api-slow = {
      text = "One request in twenty takes longer than 800 ms.", namespace = "CloudPilot", metric = "Latency"
      by   = { Service = "api" }, stat = "p95", above = 800, minutes = 15
    }
    our-fault = {
      text = "A deployment failed because of CloudPilot, not because of the customer's code or account.", namespace = "CloudPilot", metric = "OurFault"
      by   = { Service = "deployments" }, stat = "Sum", above = 0, minutes = 1
    }
    database-cpu = {
      text = "The database's processor has been busy for a quarter of an hour.", namespace = "AWS/RDS", metric = "CPUUtilization"
      by   = local.database, stat = "Average", above = 80, minutes = 15
    }
    database-connections = {
      text = "The database is about to refuse connections.", namespace = "AWS/RDS", metric = "DatabaseConnections"
      by   = local.database, stat = "Maximum", above = var.database.connections * 0.8, minutes = 5
    }
    database-storage = {
      text = "Less than 3 GB are left, although storage grows by itself.", namespace = "AWS/RDS", metric = "FreeStorageSpace"
      by   = local.database, stat = "Minimum", below = 3 * 1024 * 1024 * 1024, minutes = 10
    }
  })
  # one number out of a hundred others, once there are enough to say anything
  shares = {
    api-errors = {
      text = "More than 1% of the requests fail.", part = "Errors", whole = "Requests", by = { Service = "api" }, enough = 100, above = 1
    }
    ai-fails = {
      text   = "Every second call to the language model fails.", part = "Failed", whole = "Calls", by = { Provider = "anthropic" }
      enough = 4, above = 50
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "single" {
  for_each            = local.single
  alarm_name          = "${local.name}-${each.key}"
  alarm_description   = each.value.text
  namespace           = each.value.namespace
  metric_name         = each.value.metric
  dimensions          = each.value.by
  statistic           = startswith(each.value.stat, "p") ? null : each.value.stat
  extended_statistic  = startswith(each.value.stat, "p") ? each.value.stat : null
  comparison_operator = try(each.value.below, null) == null ? "GreaterThanThreshold" : "LessThanThreshold"
  threshold           = try(each.value.below, each.value.above)
  period              = 60
  evaluation_periods  = each.value.minutes
  treat_missing_data  = try(each.value.missing, "notBreaching")
  alarm_actions       = [aws_sns_topic.alarms.arn]
  ok_actions          = [aws_sns_topic.alarms.arn]
}

resource "aws_cloudwatch_metric_alarm" "not_sealed" {
  count               = var.seals_bucket == null ? 0 : 1
  alarm_name          = "${local.name}-logs-not-sealed"
  alarm_description   = "The ends of the activity logs were not written down for two days (python -m app.core.seals)."
  namespace           = "CloudPilot"
  metric_name         = "Sealed"
  dimensions          = { Service = "runner" }
  statistic           = "Sum"
  comparison_operator = "LessThanThreshold"
  threshold           = 1
  period              = 86400
  evaluation_periods  = 2
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.alarms.arn]
  ok_actions          = [aws_sns_topic.alarms.arn]
}

resource "aws_cloudwatch_metric_alarm" "share" {
  for_each            = local.shares
  alarm_name          = "${local.name}-${each.key}"
  alarm_description   = each.value.text
  comparison_operator = "GreaterThanThreshold"
  threshold           = each.value.above
  evaluation_periods  = 2
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alarms.arn]
  ok_actions          = [aws_sns_topic.alarms.arn]

  metric_query {
    id          = "share"
    label       = "Percent"
    expression  = "IF(whole >= ${each.value.enough}, 100 * part / whole, 0)"
    return_data = true
  }

  dynamic "metric_query" {
    for_each = { part = each.value.part, whole = each.value.whole }
    content {
      id = metric_query.key

      metric {
        namespace   = "CloudPilot"
        metric_name = metric_query.value
        dimensions  = each.value.by
        period      = 300
        stat        = "Sum"
      }
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "no_healthy_task" {
  for_each            = local.listeners
  alarm_name          = "${local.name}-${each.key}-unhealthy"
  alarm_description   = "No task of ${each.key} answers the load balancer."
  namespace           = "AWS/NetworkELB"
  metric_name         = "HealthyHostCount"
  statistic           = "Maximum"
  comparison_operator = "LessThanThreshold"
  threshold           = 1
  period              = 60
  evaluation_periods  = 5
  treat_missing_data  = "breaching"
  alarm_actions       = [aws_sns_topic.alarms.arn]
  ok_actions          = [aws_sns_topic.alarms.arn]

  dimensions = {
    LoadBalancer = split("loadbalancer/", module.balancer.arn)[1]
    TargetGroup  = split(":", module.balancer.target_group_arns[each.key])[5]
  }
}

resource "aws_budgets_budget" "month" {
  name         = local.name
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  dynamic "notification" {
    for_each = { FORECASTED = 100, ACTUAL = 80 }
    content {
      comparison_operator        = "GREATER_THAN"
      notification_type          = notification.key
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      subscriber_email_addresses = [var.alarm_email]
    }
  }
}
