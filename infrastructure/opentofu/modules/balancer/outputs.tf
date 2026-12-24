output "arn" {
  description = "Load balancer."
  value       = var.shared == null ? one(aws_lb.this[*].arn) : var.shared.arn

  # CloudFront can only use a port that a listener already serves
  depends_on = [aws_lb_listener.this]
}

output "dns_name" {
  description = "Address inside the network."
  value       = var.shared == null ? one(aws_lb.this[*].dns_name) : var.shared.dns_name
}

output "target_group_arns" {
  description = "Target group of each service."
  value       = { for name, group in aws_lb_target_group.this : name => group.arn }

  # a service can only use a target group that a listener already forwards to
  depends_on = [aws_lb_listener.this]
}
