locals {
  widgets = [
    { title = "Requests and errors", stat = "Sum", metrics = [
      ["CloudPilot", "Requests", "Service", "api"], ["CloudPilot", "Errors", "Service", "api"]
    ] },
    { title = "Latency, ms (p50, p95, p99)", stat = "p95", metrics = [
      for stat in ["p50", "p95", "p99"] : ["CloudPilot", "Latency", "Service", "api", { stat = stat, label = stat }]
    ] },
    { title = "Oldest waiting job, seconds", stat = "Maximum", metrics = [
      for queue in ["Analyses", "Deployments", "Deliveries"] : ["CloudPilot", "OldestWaiting", "Queue", queue]
    ] },
    { title = "Open jobs", stat = "Maximum", metrics = [
      for service in ["worker", "runner"] : ["CloudPilot", "OpenJobs", "Service", service]
    ] },
    { title = "Finished jobs", stat = "Sum", metrics = [
      [{ expression = "SEARCH('{CloudPilot,Action,Status} MetricName=\"Jobs\"', 'Sum', 300)", id = "jobs", region = var.region }]
    ] },
    { title = "Calls to language models", stat = "Sum", metrics = [
      [{ expression = "SEARCH('{CloudPilot,Provider} MetricName=(\"Calls\" OR \"Failed\")', 'Sum', 300)", id = "calls", region = var.region }]
    ] },
    { title = "Processor of the services, %", stat = "Average", metrics = [
      for name in sort(local.running) : ["AWS/ECS", "CPUUtilization", "ClusterName", local.name, "ServiceName", name]
    ] },
    { title = "Memory of the services, %", stat = "Average", metrics = [
      for name in sort(local.running) : ["AWS/ECS", "MemoryUtilization", "ClusterName", local.name, "ServiceName", name]
    ] },
    { title = "Database: processor, %", stat = "Average", metrics = [
      ["AWS/RDS", "CPUUtilization", "DBInstanceIdentifier", module.database.identifier]
    ] },
    { title = "Database: connections", stat = "Maximum", metrics = [
      ["AWS/RDS", "DatabaseConnections", "DBInstanceIdentifier", module.database.identifier]
    ] },
  ]
}

resource "aws_cloudwatch_dashboard" "this" {
  dashboard_name = local.name
  dashboard_body = jsonencode({
    widgets = [
      for index, widget in local.widgets : {
        type   = "metric"
        x      = (index % 2) * 12
        y      = floor(index / 2) * 6
        width  = 12
        height = 6
        properties = {
          title   = widget.title
          region  = var.region
          view    = "timeSeries"
          period  = 300
          stat    = widget.stat
          metrics = widget.metrics
        }
      }
    ]
  })
}
