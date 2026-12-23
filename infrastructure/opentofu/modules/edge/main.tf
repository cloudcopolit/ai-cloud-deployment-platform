# HTTPS for everyone, on a cloudfront.net address or the customer's own domain. CloudFront talks
# to an internal load balancer over AWS's network, so nothing else can reach the application.
#
# A Network Load Balancer, not an Application one: the latter always rewrites X-Forwarded-Proto to
# its own listener's "http", and frameworks then build http:// links, refuse secure cookies or
# redirect to HTTPS for ever.

resource "aws_lb" "this" {
  name                             = "${var.name_prefix}-nlb"
  load_balancer_type               = "network"
  internal                         = true
  subnets                          = var.subnet_ids
  security_groups                  = [var.security_group_id]
  enable_cross_zone_load_balancing = true # one task still answers through both zones
}

resource "aws_lb_target_group" "app" {
  name                 = "${var.name_prefix}-tg"
  port                 = var.container_port
  protocol             = "TCP"
  target_type          = "ip"
  vpc_id               = var.vpc_id
  deregistration_delay = 15
  preserve_client_ip   = false

  health_check {
    protocol            = "HTTP"
    path                = var.health_path
    matcher             = "200-399"
    interval            = 10
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }
}

resource "aws_lb_listener" "app" {
  load_balancer_arn = aws_lb.this.arn
  port              = 80
  protocol          = "TCP"

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.app.arn
  }
}

resource "aws_cloudfront_vpc_origin" "this" {
  vpc_origin_endpoint_config {
    name                   = "${var.name_prefix}-origin"
    arn                    = aws_lb.this.arn
    http_port              = 80
    https_port             = 443
    origin_protocol_policy = "http-only"

    origin_ssl_protocols {
      items    = ["TLSv1.2"]
      quantity = 1
    }
  }

  depends_on = [aws_lb_listener.app]
}

# Private environments: only these addresses get past CloudFront (no monthly fee, unlike a WAF).
resource "aws_cloudfront_function" "access" {
  count   = length(var.allowed_cidrs) > 0 ? 1 : 0
  name    = "${var.name_prefix}-access"
  runtime = "cloudfront-js-2.0"
  comment = "Allows the addresses listed for this environment"
  publish = true
  code    = templatefile("${path.module}/access.js.tftpl", { allowed_cidrs = var.allowed_cidrs })
}

locals {
  # AWS managed policies, the same in every account. Responses are cached only when the
  # application itself says so with Cache-Control, and the cache key includes cookies.
  cache_by_origin_headers = "4cc15a8a-d715-48a4-82b8-cc0b614638fe"
  forward_everything      = "216adef6-5c7f-47e4-b989-5492eafa07d3"
}

# A web application firewall costs about $6 a month before traffic: offered, never forced.
# trivy:ignore:AWS-0010
# trivy:ignore:AWS-0011
resource "aws_cloudfront_distribution" "this" { # nosemgrep: terraform.aws.security.aws-cloudfront-insecure-tls.aws-insecure-cloudfront-distribution-tls-version
  enabled         = true
  comment         = "CloudPilot ${var.name_prefix}"
  http_version    = "http2and3"
  is_ipv6_enabled = length(var.allowed_cidrs) == 0 # the access list holds IPv4 addresses
  price_class     = "PriceClass_200"               # every region but South America and Oceania
  aliases         = var.domain == null ? [] : [var.domain.name]

  origin {
    origin_id   = "app"
    domain_name = aws_lb.this.dns_name

    vpc_origin_config {
      vpc_origin_id            = aws_cloudfront_vpc_origin.this.id
      origin_read_timeout      = 60
      origin_keepalive_timeout = 5
    }

    custom_header {
      name  = "X-Forwarded-Proto"
      value = "https"
    }
  }

  default_cache_behavior {
    target_origin_id         = "app"
    viewer_protocol_policy   = "redirect-to-https"
    allowed_methods          = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods           = ["GET", "HEAD"]
    compress                 = true
    cache_policy_id          = local.cache_by_origin_headers
    origin_request_policy_id = local.forward_everything

    dynamic "function_association" {
      for_each = aws_cloudfront_function.access
      content {
        event_type   = "viewer-request"
        function_arn = function_association.value.arn
      }
    }
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = var.domain == null
    acm_certificate_arn            = try(var.domain.certificate_arn, null)
    ssl_support_method             = var.domain == null ? null : "sni-only"
    minimum_protocol_version       = var.domain == null ? "TLSv1" : "TLSv1.2_2021"
  }
}
