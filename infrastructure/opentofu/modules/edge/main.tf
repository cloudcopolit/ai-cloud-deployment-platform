# HTTPS for everyone, on a cloudfront.net address or the customer's own domain. CloudFront reads
# static files from a private bucket and talks to services through the internal load balancer over
# AWS's network, so there is no other way in.

locals {
  # AWS managed policies, the same in every account.
  cache_files             = "658327ea-f89d-4fab-a63d-7e88639e58f6" # as long as the file's own headers say
  cache_by_origin_headers = "4cc15a8a-d715-48a4-82b8-cc0b614638fe" # only when the application says so; cookies are part of the key
  forward_everything      = "216adef6-5c7f-47e4-b989-5492eafa07d3"

  private = length(var.allowed_cidrs) > 0
  # what answers everything no other path claims: the site, or the service at "/"
  main = var.site != null ? "site" : one([for name, service in var.services : name if service.path == "/"])
  # "/api" itself and everything below it, the longest pattern first: CloudFront takes the first match
  owners = merge([
    for name, service in var.services : { for pattern in [service.path, "${service.path}/*"] : pattern => name }
    if service.path != "/"
  ]...)
  patterns = [for key in sort([for pattern in keys(local.owners) : format("%04d%s", 9999 - length(pattern), pattern)]) : substr(key, 4, -1)]
  functions = merge(
    var.site == null ? {} : { site = { kind = var.site.spa ? "app" : "pages", prefix = "" } },
    { for name, service in var.services : name => { kind = service.strip_path ? "strip" : "none", prefix = service.path }
    if local.private || service.strip_path },
    { for name in keys(var.buckets) : "files-${name}" => { kind = "strip", prefix = "/_files/${name}" } },
  )
}

# Making one takes minutes. An environment in the network of another one gets a door that is there.
resource "aws_cloudfront_vpc_origin" "this" {
  for_each = { for name, service in var.services : name => service if !contains(keys(var.doors), name) }

  vpc_origin_endpoint_config {
    name                   = "${var.name_prefix}-${each.key}"
    arn                    = var.load_balancer.arn
    http_port              = each.value.listener_port
    https_port             = 443
    origin_protocol_policy = "http-only"

    origin_ssl_protocols {
      items    = ["TLSv1.2"]
      quantity = 1
    }
  }
}

resource "aws_cloudfront_origin_access_control" "site" {
  count                             = var.site == null && length(var.buckets) == 0 ? 0 : 1
  name                              = "${var.name_prefix}-site"
  description                       = "Lets only this account's distributions read the files"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

# The access list costs nothing per month, unlike a WAF.
resource "aws_cloudfront_function" "this" {
  for_each = local.functions
  name     = "${var.name_prefix}-${each.key}"
  runtime  = "cloudfront-js-2.0"
  comment  = "Access list and paths of ${each.key}"
  publish  = true
  code     = templatefile("${path.module}/request.js.tftpl", { allowed_cidrs = var.allowed_cidrs, rewrite = each.value })
}

# A web application firewall costs about $6 a month before traffic: offered, never forced.
# trivy:ignore:AWS-0010
# trivy:ignore:AWS-0011
resource "aws_cloudfront_distribution" "this" { # nosemgrep: terraform.aws.security.aws-cloudfront-insecure-tls.aws-insecure-cloudfront-distribution-tls-version
  enabled         = true
  comment         = "CloudPilot ${var.name_prefix}"
  http_version    = "http2and3"
  is_ipv6_enabled = !local.private   # the access list holds IPv4 addresses
  price_class     = "PriceClass_200" # every region but South America and Oceania
  aliases         = var.domain == null ? [] : [var.domain.name]
  web_acl_id      = var.web_acl_arn

  # Reaching every place of CloudFront takes minutes. The runner starts the services in that time
  # and waits itself where it matters: when an address that is in use gets something new.
  wait_for_deployment = false

  dynamic "origin" {
    for_each = var.site == null ? [] : [var.site]
    content {
      origin_id                = "site"
      domain_name              = origin.value.bucket_domain
      origin_path              = "/${origin.value.release}" # each release has its own folder
      origin_access_control_id = aws_cloudfront_origin_access_control.site[0].id
    }
  }

  dynamic "origin" {
    for_each = var.buckets
    content {
      origin_id                = "files-${origin.key}"
      domain_name              = origin.value
      origin_access_control_id = aws_cloudfront_origin_access_control.site[0].id
    }
  }

  dynamic "origin" {
    for_each = var.services
    content {
      origin_id   = origin.key
      domain_name = var.load_balancer.dns_name

      vpc_origin_config {
        vpc_origin_id            = contains(keys(var.doors), origin.key) ? var.doors[origin.key] : aws_cloudfront_vpc_origin.this[origin.key].id
        origin_read_timeout      = 60
        origin_keepalive_timeout = 5
      }

      custom_header {
        name  = "X-Forwarded-Proto"
        value = "https"
      }
    }
  }

  default_cache_behavior {
    target_origin_id         = local.main
    viewer_protocol_policy   = "redirect-to-https"
    allowed_methods          = var.site != null ? ["GET", "HEAD", "OPTIONS"] : ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods           = ["GET", "HEAD"]
    compress                 = true
    cache_policy_id          = var.site != null ? local.cache_files : local.cache_by_origin_headers
    origin_request_policy_id = var.site != null ? null : local.forward_everything

    dynamic "function_association" {
      for_each = contains(keys(local.functions), local.main) ? [local.main] : []
      content {
        event_type   = "viewer-request"
        function_arn = aws_cloudfront_function.this[function_association.value].arn
      }
    }
  }

  dynamic "ordered_cache_behavior" {
    for_each = var.buckets
    content {
      path_pattern           = "/_files/${ordered_cache_behavior.key}/*"
      target_origin_id       = "files-${ordered_cache_behavior.key}"
      viewer_protocol_policy = "redirect-to-https"
      allowed_methods        = ["GET", "HEAD", "OPTIONS"]
      cached_methods         = ["GET", "HEAD"]
      compress               = true
      cache_policy_id        = local.cache_files

      function_association {
        event_type   = "viewer-request"
        function_arn = aws_cloudfront_function.this["files-${ordered_cache_behavior.key}"].arn
      }
    }
  }

  dynamic "ordered_cache_behavior" {
    for_each = local.patterns
    content {
      path_pattern             = ordered_cache_behavior.value
      target_origin_id         = local.owners[ordered_cache_behavior.value]
      viewer_protocol_policy   = "redirect-to-https"
      allowed_methods          = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
      cached_methods           = ["GET", "HEAD"]
      compress                 = true
      cache_policy_id          = local.cache_by_origin_headers
      origin_request_policy_id = local.forward_everything

      dynamic "function_association" {
        for_each = contains(keys(local.functions), local.owners[ordered_cache_behavior.value]) ? [local.owners[ordered_cache_behavior.value]] : []
        content {
          event_type   = "viewer-request"
          function_arn = aws_cloudfront_function.this[function_association.value].arn
        }
      }
    }
  }

  # Only for a site on its own: with services behind the same address these pages would replace the
  # answers of an API too. A private bucket says 403 for a file that does not exist.
  dynamic "custom_error_response" {
    for_each = var.site != null && length(var.services) == 0 ? [403, 404] : []
    content {
      error_code            = custom_error_response.value
      response_code         = 404
      response_page_path    = "/404.html"
      error_caching_min_ttl = 10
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
