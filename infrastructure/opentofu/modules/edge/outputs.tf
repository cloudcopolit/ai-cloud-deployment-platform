output "url" {
  description = "Address of the application."
  value       = "https://${var.domain == null ? aws_cloudfront_distribution.this.domain_name : var.domain.name}"
}

output "cloudfront_domain" {
  description = "Target of the customer's DNS record; also answers without a custom domain."
  value       = aws_cloudfront_distribution.this.domain_name
}

output "distribution_id" {
  description = "CloudFront distribution."
  value       = aws_cloudfront_distribution.this.id
}

output "target_group_arn" {
  description = "Target group the tasks register in."
  value       = aws_lb_target_group.app.arn

  # a service can only use a target group that a listener already forwards to
  depends_on = [aws_lb_listener.app]
}

output "access_function_names" {
  description = "Access list functions; none for a public application."
  value       = aws_cloudfront_function.access[*].name
}
