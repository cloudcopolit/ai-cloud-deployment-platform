# Files that the application itself writes. Every bucket is private; the containers use the role they
# have, and visitors read the files of a public one through CloudFront.

resource "aws_s3_bucket" "this" { # nosemgrep: terraform.aws.security.aws-s3-bucket-versioning-not-enabled.aws-s3-bucket-versioning-not-enabled, terraform.aws.security.aws-s3-bucket-logging-not-enabled.aws-s3-bucket-logging-not-enabled
  for_each      = var.buckets
  bucket        = "${var.name_prefix}-${each.key}"
  force_destroy = true # the files end with the environment, which is what its removal says
}

resource "aws_s3_bucket_public_access_block" "this" {
  for_each                = var.buckets
  bucket                  = aws_s3_bucket.this[each.key].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "this" {
  for_each = var.buckets
  bucket   = aws_s3_bucket.this[each.key].id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_ownership_controls" "this" {
  for_each = var.buckets
  bucket   = aws_s3_bucket.this[each.key].id

  rule {
    object_ownership = "BucketOwnerPreferred" # applications that ask for an ACL are not refused
  }
}

resource "aws_s3_bucket_cors_configuration" "this" {
  for_each = var.buckets
  bucket   = aws_s3_bucket.this[each.key].id

  cors_rule {
    allowed_origins = var.allowed_origins
    allowed_methods = ["GET", "HEAD", "PUT", "POST"]
    allowed_headers = ["*"]
    expose_headers  = ["ETag"]
    max_age_seconds = 3600
  }
}
