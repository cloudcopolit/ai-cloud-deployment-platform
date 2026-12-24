# One internal load balancer for every service that listens on a port. CloudFront reaches the
# public ones through it, and the services reach each other.
#
# A Network Load Balancer, not an Application one: the latter always rewrites X-Forwarded-Proto to
# its own listener's "http", also what the entrance of another service has said (ADR-100).
#
# An environment in the network of another one uses that one's balancer, on ports kept for guests.

resource "aws_lb" "this" {
  count                            = var.shared == null ? 1 : 0
  name                             = "${var.name_prefix}-nlb"
  load_balancer_type               = "network"
  internal                         = true
  subnets                          = var.subnet_ids
  security_groups                  = var.security_group_ids
  enable_cross_zone_load_balancing = true # one task still answers through both zones

  lifecycle {
    precondition {
      condition     = length(distinct(values(var.services)[*].listener_port)) == length(var.services)
      error_message = "Two services got the same listener port; rename one of them."
    }
  }
}

resource "aws_lb_target_group" "this" {
  for_each             = var.services
  name                 = "${var.name_prefix}-${each.key}"
  port                 = each.value.port
  protocol             = "TCP"
  target_type          = "ip"
  vpc_id               = var.vpc_id
  deregistration_delay = 15
  preserve_client_ip   = false

  health_check {
    # the port of an entrance is open before its application is, and says 502 for as long
    protocol            = each.value.health_path == null && !each.value.public ? "TCP" : "HTTP"
    path                = each.value.health_path == null && each.value.public ? "/" : each.value.health_path
    matcher             = each.value.health_path == null ? (each.value.public ? "200-501" : null) : each.value.health_known ? "200-399" : "200-499"
    interval            = 10
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }
}

resource "aws_lb_listener" "this" {
  for_each          = var.services
  load_balancer_arn = var.shared == null ? aws_lb.this[0].arn : var.shared.arn
  port              = each.value.listener_port
  protocol          = "TCP"

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.this[each.key].arn
  }
}
