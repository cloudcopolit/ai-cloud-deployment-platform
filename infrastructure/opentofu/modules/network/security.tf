# Who may talk to whom, in one file: CloudFront -> load balancer -> tasks -> database and cache.

locals {
  service_ports = toset([for port in var.service_ports : tostring(port)])
}

data "aws_ec2_managed_prefix_list" "cloudfront" {
  name = "com.amazonaws.global.cloudfront.origin-facing"
}

resource "aws_security_group" "edge" {
  name        = "${var.name_prefix}-edge"
  description = "Load balancer: traffic from CloudFront only"
  vpc_id      = aws_vpc.this.id
}

# One range for every service: the prefix list alone fills most of the 60 rules a group may have.
resource "aws_vpc_security_group_ingress_rule" "edge_from_cloudfront" {
  security_group_id = aws_security_group.edge.id
  prefix_list_id    = data.aws_ec2_managed_prefix_list.cloudfront.id
  ip_protocol       = "tcp"
  from_port         = var.listener_ports.from
  to_port           = var.listener_ports.to
  description       = "From CloudFront"
}

# Services call each other through the load balancer, so they always reach a healthy task.
resource "aws_vpc_security_group_ingress_rule" "edge_from_task" {
  security_group_id            = aws_security_group.edge.id
  referenced_security_group_id = aws_security_group.task.id
  ip_protocol                  = "tcp"
  from_port                    = var.listener_ports.from
  to_port                      = var.listener_ports.to
  description                  = "From the services of this environment"
}

resource "aws_vpc_security_group_egress_rule" "edge_to_task" {
  for_each                     = local.service_ports
  security_group_id            = aws_security_group.edge.id
  referenced_security_group_id = aws_security_group.task.id
  ip_protocol                  = "tcp"
  from_port                    = tonumber(each.value)
  to_port                      = tonumber(each.value)
  description                  = "To the tasks only"
}

resource "aws_security_group" "task" {
  name        = "${var.name_prefix}-task"
  description = "Task: traffic from the load balancer only"
  vpc_id      = aws_vpc.this.id
}

resource "aws_vpc_security_group_ingress_rule" "task_from_edge" {
  for_each                     = local.service_ports
  security_group_id            = aws_security_group.task.id
  referenced_security_group_id = aws_security_group.edge.id
  ip_protocol                  = "tcp"
  from_port                    = tonumber(each.value)
  to_port                      = tonumber(each.value)
  description                  = "From the load balancer"
}

resource "aws_vpc_security_group_egress_rule" "task_to_edge" {
  security_group_id            = aws_security_group.task.id
  referenced_security_group_id = aws_security_group.edge.id
  ip_protocol                  = "tcp"
  from_port                    = var.listener_ports.from
  to_port                      = var.listener_ports.to
  description                  = "To the other services of this environment"
}

# HTTPS is always open: image pulls, Secrets Manager and logs use public endpoints because there
# is no NAT gateway (ADR-024). Other ports are the ones the customer listed for this environment.
# trivy:ignore:AWS-0104
resource "aws_vpc_security_group_egress_rule" "task_to_internet" {
  for_each          = toset([for port in distinct(concat([443], var.egress_ports)) : tostring(port)])
  security_group_id = aws_security_group.task.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = tonumber(each.value)
  to_port           = tonumber(each.value)
  description       = "Outbound port ${each.value}"
}

resource "aws_security_group" "database" {
  count       = var.database_port == null ? 0 : 1
  name        = "${var.name_prefix}-db"
  description = "Database: traffic from the task only"
  vpc_id      = aws_vpc.this.id
}

resource "aws_vpc_security_group_egress_rule" "task_to_database" {
  count                        = var.database_port == null ? 0 : 1
  security_group_id            = aws_security_group.task.id
  referenced_security_group_id = aws_security_group.database[0].id
  ip_protocol                  = "tcp"
  from_port                    = var.database_port
  to_port                      = var.database_port
  description                  = "To the database"
}

resource "aws_vpc_security_group_ingress_rule" "database_from_task" {
  count                        = var.database_port == null ? 0 : 1
  security_group_id            = aws_security_group.database[0].id
  referenced_security_group_id = aws_security_group.task.id
  ip_protocol                  = "tcp"
  from_port                    = var.database_port
  to_port                      = var.database_port
  description                  = "From the task"
}

resource "aws_security_group" "cache" {
  count       = var.cache_port == null ? 0 : 1
  name        = "${var.name_prefix}-cache"
  description = "Cache: traffic from the tasks only"
  vpc_id      = aws_vpc.this.id
}

resource "aws_vpc_security_group_egress_rule" "task_to_cache" {
  count                        = var.cache_port == null ? 0 : 1
  security_group_id            = aws_security_group.task.id
  referenced_security_group_id = aws_security_group.cache[0].id
  ip_protocol                  = "tcp"
  from_port                    = var.cache_port
  to_port                      = var.cache_port
  description                  = "To the cache only"
}

resource "aws_vpc_security_group_ingress_rule" "cache_from_task" {
  count                        = var.cache_port == null ? 0 : 1
  security_group_id            = aws_security_group.cache[0].id
  referenced_security_group_id = aws_security_group.task.id
  ip_protocol                  = "tcp"
  from_port                    = var.cache_port
  to_port                      = var.cache_port
  description                  = "From the tasks"
}

# ───────────── an application of many containers: they call each other by name, and only each other
resource "aws_vpc_security_group_ingress_rule" "task_from_task" {
  count                        = var.speak_to_each_other ? 1 : 0
  security_group_id            = aws_security_group.task.id
  referenced_security_group_id = aws_security_group.task.id
  ip_protocol                  = "tcp"
  from_port                    = 0
  to_port                      = 65535
  description                  = "From the other containers of this environment"
}

resource "aws_vpc_security_group_egress_rule" "task_to_task" {
  count                        = var.speak_to_each_other ? 1 : 0
  security_group_id            = aws_security_group.task.id
  referenced_security_group_id = aws_security_group.task.id
  ip_protocol                  = "tcp"
  from_port                    = 0
  to_port                      = 65535
  description                  = "To the other containers of this environment"
}

resource "aws_security_group" "folders" {
  count       = var.folders ? 1 : 0
  name        = "${var.name_prefix}-folders"
  description = "Shared folders: traffic from the tasks only"
  vpc_id      = aws_vpc.this.id
}

resource "aws_vpc_security_group_egress_rule" "task_to_folders" {
  count                        = var.folders ? 1 : 0
  security_group_id            = aws_security_group.task.id
  referenced_security_group_id = aws_security_group.folders[0].id
  ip_protocol                  = "tcp"
  from_port                    = 2049
  to_port                      = 2049
  description                  = "To the shared folders"
}

resource "aws_vpc_security_group_ingress_rule" "folders_from_task" {
  count                        = var.folders ? 1 : 0
  security_group_id            = aws_security_group.folders[0].id
  referenced_security_group_id = aws_security_group.task.id
  ip_protocol                  = "tcp"
  from_port                    = 2049
  to_port                      = 2049
  description                  = "From the tasks"
}
