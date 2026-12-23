output "url" {
  description = "Where customers open CloudPilot. The API is at /api."
  value       = local.site_url

  precondition {
    condition     = local.connections <= var.database.connections * 0.9
    error_message = "At their largest the services open ${local.connections} connections; the database allows ${var.database.connections}. Choose a larger database or fewer tasks."
  }
}

output "ops_url" {
  description = "Where staff open the operations console."
  value       = local.ops_url
}

output "dns" {
  description = "Targets for the DNS records of the domains."
  value       = { site = module.site.cloudfront_domain, ops = module.ops_site.cloudfront_domain }
}

output "outgoing_address" {
  description = "The one address CloudPilot's requests come from."
  value       = aws_eip.outgoing.public_ip
}

output "platform_role_arn" {
  description = "The role customers trust."
  value       = aws_iam_role.platform.arn
}

output "app_secret_names" {
  description = "Names the secret of the applications must hold."
  value       = sort(distinct(flatten([for service, names in local.app_secret : keys(names)])))
}

# What the workflow needs to run the release task and to watch the services.
output "release" {
  description = "Cluster, one-off task and network of a release."
  value = {
    cluster         = aws_ecs_cluster.this.name
    services        = { for name in local.running : name => aws_ecs_task_definition.this[name].arn }
    task            = aws_ecs_task_definition.this["release"].arn
    subnets         = aws_subnet.private[*].id
    security_groups = [aws_security_group.service["release"].id]
    log_group       = aws_cloudwatch_log_group.this["release"].name
  }
}
