# Where the ends of all activity logs are written down once a day (backend/app/core/seals.py). It is
# made here and not with the platform: neither the workflow nor a process of CloudPilot can change
# or delete what is in it, and with COMPLIANCE nobody can, not even the account's owner.
resource "aws_s3_bucket" "seals" {
  bucket              = "cloudpilot-platform-seals-${local.account}"
  object_lock_enabled = true

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_versioning" "seals" {
  bucket = aws_s3_bucket.seals.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_object_lock_configuration" "seals" {
  bucket = aws_s3_bucket.seals.id

  rule {
    default_retention {
      mode = var.seal_mode
      days = var.seal_days
    }
  }

  depends_on = [aws_s3_bucket_versioning.seals]
}

# Hashes and ids, no names: a key of our own would protect nothing more.
# trivy:ignore:AWS-0132
resource "aws_s3_bucket_server_side_encryption_configuration" "seals" {
  bucket = aws_s3_bucket.seals.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "seals" {
  bucket                  = aws_s3_bucket.seals.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_policy" "seals" {
  bucket = aws_s3_bucket.seals.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "OnlyWithTls"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.seals.arn, "${aws_s3_bucket.seals.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })

  depends_on = [aws_s3_bucket_public_access_block.seals]
}
