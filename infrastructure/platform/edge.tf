# One address for the site and its API, so the session cookie never belongs to two sites; another
# address, open to listed networks only, for the operations console.

module "balancer" {
  source            = "../opentofu/modules/balancer"
  name_prefix       = local.name
  vpc_id            = aws_vpc.this.id
  subnet_ids        = aws_subnet.private[*].id
  security_group_id = aws_security_group.balancer.id
  services = {
    for name, listener in local.listeners : name => {
      port          = local.ports[name].port
      listener_port = listener
      health_path   = local.ports[name].health_path
    }
  }
}

module "site" {
  source        = "../opentofu/modules/edge"
  name_prefix   = local.name
  load_balancer = { arn = module.balancer.arn, dns_name = module.balancer.dns_name }
  domain        = var.domain
  web_acl_arn   = aws_wafv2_web_acl.site.arn
  services = {
    frontend = { listener_port = local.listeners["frontend"], path = "/", strip_path = false }
    api      = { listener_port = local.listeners["api"], path = "/api", strip_path = true }
  }
}

module "ops_site" {
  source        = "../opentofu/modules/edge"
  name_prefix   = "${local.name}-ops"
  load_balancer = { arn = module.balancer.arn, dns_name = module.balancer.dns_name }
  domain        = var.ops_domain
  allowed_cidrs = var.staff_addresses
  services = {
    ops = { listener_port = local.listeners["ops"], path = "/", strip_path = false }
  }
}

# The API counts its own limits per person and team. This one stops a flood before it costs
# anything: requests from one address in five minutes.
resource "aws_wafv2_web_acl" "site" {
  provider    = aws.global
  name        = local.name
  description = "Floods and addresses known for abuse"
  scope       = "CLOUDFRONT"

  default_action {
    allow {}
  }

  rule {
    name     = "flood"
    priority = 1

    action {
      block {}
    }

    statement {
      rate_based_statement {
        limit              = 3000
        aggregate_key_type = "IP"
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "flood"
      sampled_requests_enabled   = true
    }
  }

  rule {
    name     = "known-abuse"
    priority = 2

    override_action {
      none {}
    }

    statement {
      managed_rule_group_statement {
        vendor_name = "AWS"
        name        = "AWSManagedRulesAmazonIpReputationList"
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "known-abuse"
      sampled_requests_enabled   = true
    }
  }

  visibility_config {
    cloudwatch_metrics_enabled = true
    metric_name                = local.name
    sampled_requests_enabled   = true
  }
}
