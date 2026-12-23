# Who may talk to whom. Services find each other through the load balancer, so a call always reaches
# a healthy task: CloudFront -> balancer -> site, API and console; site -> API; console -> its API;
# runner -> proxy; and four of them -> database.

data "aws_ec2_managed_prefix_list" "cloudfront" {
  name = "com.amazonaws.global.cloudfront.origin-facing"
}

locals {
  # caller -> services it calls through the balancer
  calls = { frontend = ["api"], ops = ["ops-api"], runner = ["proxy"] }
  call_rules = merge([
    for caller, called in local.calls : { for name in called : "${caller}/${name}" => { caller = caller, port = local.listeners[name] } }
  ]...)
  uses_database = toset(["api", "worker", "runner", "ops-api", "release"])
  # the runner holds the key customers' servers obey and works inside customers' accounts: its only
  # way out is the proxy, which reaches AWS and nothing else (ADR-026)
  uses_internet = setsubtract(local.all_services, ["runner"])
}

resource "aws_security_group" "balancer" {
  name        = "${local.name}-balancer"
  description = "Load balancer: CloudFront and our own services"
  vpc_id      = aws_vpc.this.id
}

resource "aws_vpc_security_group_ingress_rule" "balancer_from_cloudfront" {
  security_group_id = aws_security_group.balancer.id
  prefix_list_id    = data.aws_ec2_managed_prefix_list.cloudfront.id
  ip_protocol       = "tcp"
  from_port         = local.listeners["frontend"]
  to_port           = local.listeners["ops"]
  description       = "Site, API and console from CloudFront"
}

resource "aws_vpc_security_group_ingress_rule" "balancer_from_service" {
  for_each                     = local.call_rules
  security_group_id            = aws_security_group.balancer.id
  referenced_security_group_id = aws_security_group.service[each.value.caller].id
  ip_protocol                  = "tcp"
  from_port                    = each.value.port
  to_port                      = each.value.port
  description                  = "From ${each.value.caller}"
}

resource "aws_vpc_security_group_egress_rule" "balancer_to_service" {
  for_each                     = local.listeners
  security_group_id            = aws_security_group.balancer.id
  referenced_security_group_id = aws_security_group.service[each.key].id
  ip_protocol                  = "tcp"
  from_port                    = local.ports[each.key].port
  to_port                      = local.ports[each.key].port
  description                  = "To ${each.key}"
}

resource "aws_security_group" "service" {
  for_each    = local.all_services
  name        = "${local.name}-${each.value}"
  description = "Tasks of ${each.value}"
  vpc_id      = aws_vpc.this.id
}

resource "aws_vpc_security_group_ingress_rule" "service_from_balancer" {
  for_each                     = local.listeners
  security_group_id            = aws_security_group.service[each.key].id
  referenced_security_group_id = aws_security_group.balancer.id
  ip_protocol                  = "tcp"
  from_port                    = local.ports[each.key].port
  to_port                      = local.ports[each.key].port
  description                  = "From the load balancer"
}

resource "aws_vpc_security_group_egress_rule" "service_to_balancer" {
  for_each                     = local.call_rules
  security_group_id            = aws_security_group.service[each.value.caller].id
  referenced_security_group_id = aws_security_group.balancer.id
  ip_protocol                  = "tcp"
  from_port                    = each.value.port
  to_port                      = each.value.port
  description                  = "To another service"
}

# HTTPS to GitHub, language models, AWS and the applications of customers.
# trivy:ignore:AWS-0104
resource "aws_vpc_security_group_egress_rule" "service_to_internet" {
  for_each          = local.uses_internet
  security_group_id = aws_security_group.service[each.value].id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  description       = "HTTPS"
}

# The health check of an application on a customer's own server, which has a port instead of a domain
# at first (backend/app/servers/plan.py). The worker refuses private addresses itself.
# trivy:ignore:AWS-0104
resource "aws_vpc_security_group_egress_rule" "worker_to_servers" {
  security_group_id = aws_security_group.service["worker"].id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 8080
  to_port           = 8999
  description       = "Applications on servers of customers"
}

# Messages about alerts and approvals, when a mail server is set (backend/app/alerts/send.py).
# trivy:ignore:AWS-0104
resource "aws_vpc_security_group_egress_rule" "worker_to_mail" {
  count             = lookup(var.settings, "SMTP_HOST", "") == "" ? 0 : 1
  security_group_id = aws_security_group.service["worker"].id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = tonumber(lookup(var.settings, "SMTP_PORT", "587"))
  to_port           = tonumber(lookup(var.settings, "SMTP_PORT", "587"))
  description       = "Mail server"
}

# To start: image, secrets and log through the addresses inside the VPC.
resource "aws_vpc_security_group_egress_rule" "runner_to_endpoints" {
  security_group_id            = aws_security_group.service["runner"].id
  referenced_security_group_id = aws_security_group.endpoints.id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
  description                  = "Image, secrets and log"
}

resource "aws_vpc_security_group_egress_rule" "runner_to_s3" {
  security_group_id = aws_security_group.service["runner"].id
  prefix_list_id    = aws_vpc_endpoint.s3.prefix_list_id
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  description       = "Layers of the image"
}

resource "aws_security_group" "endpoints" {
  name        = "${local.name}-endpoints"
  description = "AWS services inside the VPC"
  vpc_id      = aws_vpc.this.id
}

resource "aws_vpc_security_group_ingress_rule" "endpoints_from_vpc" {
  security_group_id = aws_security_group.endpoints.id
  cidr_ipv4         = aws_vpc.this.cidr_block
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  description       = "Every task"
}

resource "aws_security_group" "database" {
  name        = "${local.name}-database"
  description = "Database: only the services that use it"
  vpc_id      = aws_vpc.this.id
}

resource "aws_vpc_security_group_ingress_rule" "database_from_service" {
  for_each                     = local.uses_database
  security_group_id            = aws_security_group.database.id
  referenced_security_group_id = aws_security_group.service[each.value].id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
  description                  = "From ${each.value}"
}

resource "aws_vpc_security_group_egress_rule" "service_to_database" {
  for_each                     = local.uses_database
  security_group_id            = aws_security_group.service[each.value].id
  referenced_security_group_id = aws_security_group.database.id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
  description                  = "To the database"
}
