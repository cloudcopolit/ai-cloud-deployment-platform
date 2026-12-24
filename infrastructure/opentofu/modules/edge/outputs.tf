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

output "function_names" {
  description = "Functions that check addresses or rewrite paths."
  value       = [for function in aws_cloudfront_function.this : function.name]
}

output "paths" {
  description = "Patterns in the order CloudFront tries them, with the service that answers."
  value       = [for pattern in local.patterns : { pattern = pattern, service = local.owners[pattern] }]
}

output "distribution_arn" {
  description = "Named in the policy of the buckets that CloudFront reads."
  value       = aws_cloudfront_distribution.this.arn
}
