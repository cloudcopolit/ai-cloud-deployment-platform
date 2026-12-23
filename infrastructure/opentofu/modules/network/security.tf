# Who may talk to whom, in one file: CloudFront -> load balancer -> task -> database.

data "aws_ec2_managed_prefix_list" "cloudfront" {
  name = "com.amazonaws.global.cloudfront.origin-facing"
}

resource "aws_security_group" "edge" {
  name        = "${var.name_prefix}-edge"
  description = "Load balancer: traffic from CloudFront only"
  vpc_id      = aws_vpc.this.id
}

resource "aws_vpc_security_group_ingress_rule" "edge_from_cloudfront" {
  security_group_id = aws_security_group.edge.id
  prefix_list_id    = data.aws_ec2_managed_prefix_list.cloudfront.id
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
  description       = "From CloudFront"
}

resource "aws_vpc_security_group_egress_rule" "edge_to_task" {
  security_group_id            = aws_security_group.edge.id
  referenced_security_group_id = aws_security_group.task.id
  ip_protocol                  = "tcp"
  from_port                    = var.container_port
  to_port                      = var.container_port
  description                  = "To the task only"
}

resource "aws_security_group" "task" {
  name        = "${var.name_prefix}-task"
  description = "Task: traffic from the load balancer only"
  vpc_id      = aws_vpc.this.id
}

resource "aws_vpc_security_group_ingress_rule" "task_from_edge" {
  security_group_id            = aws_security_group.task.id
  referenced_security_group_id = aws_security_group.edge.id
  ip_protocol                  = "tcp"
  from_port                    = var.container_port
  to_port                      = var.container_port
  description                  = "From the load balancer"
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
