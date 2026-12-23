data "aws_caller_identity" "this" {}

locals {
  account = data.aws_caller_identity.this.account_id
  roles   = "arn:aws:iam::${local.account}:role/cloudpilot-platform/*"
}

# ───────────────────────── state ─────────────────────────
# Holds the state, which knows the database's passwords, and the plans that wait for approval.
resource "aws_s3_bucket" "state" {
  bucket = "cloudpilot-platform-state-${local.account}"

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id

  versioning_configuration {
    status = "Enabled"
  }
}

# A key of our own would add a second permission to the same two roles that may open the bucket.
# trivy:ignore:AWS-0132
resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_policy" "state" {
  bucket = aws_s3_bucket.state.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "OnlyWithTls"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.state.arn, "${aws_s3_bucket.state.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })

  depends_on = [aws_s3_bucket_public_access_block.state]
}

resource "aws_s3_bucket_lifecycle_configuration" "state" {
  bucket = aws_s3_bucket.state.id

  rule {
    id     = "plans"
    status = "Enabled"

    filter {
      prefix = "plans/"
    }

    expiration {
      days = 7
    }

    noncurrent_version_expiration {
      noncurrent_days = 1
    }
  }
}

# ───────────────────────── images ─────────────────────────
resource "aws_ecr_repository" "this" {
  for_each             = toset(["api", "runner", "frontend", "ops", "proxy"])
  name                 = "cloudpilot-platform/${each.value}"
  image_tag_mutability = "IMMUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_lifecycle_policy" "this" {
  for_each   = aws_ecr_repository.this
  repository = each.value.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "The last 30 releases can be brought back"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 30 }
      action       = { type = "expire" }
    }]
  })
}

# ───────────────────────── keys ─────────────────────────
# Keys of other services, as one JSON object. A person writes them before the first release
# (RUNBOOK.md, 9): neither OpenTofu nor GitHub ever sees them.
resource "aws_secretsmanager_secret" "app" {
  name                    = "cloudpilot/platform-production/app"
  description             = "Keys of GitHub, language models and customers' servers"
  recovery_window_in_days = 30
}

# ───────────────────────── GitHub ─────────────────────────
resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

locals {
  github = {
    for name, environment in { plan = var.plan_environment, apply = var.apply_environment, programs = var.programs_environment } : name => jsonencode({
      Version = "2012-10-17"
      Statement = [{
        Effect    = "Allow"
        Principal = { Federated = aws_iam_openid_connect_provider.github.arn }
        Action    = "sts:AssumeRoleWithWebIdentity"
        Condition = {
          StringEquals = {
            "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
            "token.actions.githubusercontent.com:sub" = "repo:${var.repository}:environment:${environment}"
          }
        }
      }]
    })
  }
}

# Builds images and says what would change. It reads, and writes images, plans and the lock.
resource "aws_iam_role" "plan" {
  name               = "cloudpilot-platform-plan"
  assume_role_policy = local.github["plan"]
}

resource "aws_iam_role_policy_attachment" "plan_reads" {
  role       = aws_iam_role.plan.name
  policy_arn = "arn:aws:iam::aws:policy/ReadOnlyAccess"
}

resource "aws_iam_role_policy" "plan" {
  name = "images-and-plans"
  role = aws_iam_role.plan.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "ecr:GetAuthorizationToken"
        Resource = "*"
      },
      {
        Effect   = "Allow"
        Action   = ["ecr:BatchCheckLayerAvailability", "ecr:CompleteLayerUpload", "ecr:InitiateLayerUpload", "ecr:PutImage", "ecr:UploadLayerPart"]
        Resource = values(aws_ecr_repository.this)[*].arn
      },
      {
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:DeleteObject"]
        Resource = ["${aws_s3_bucket.state.arn}/plans/*", "${aws_s3_bucket.state.arn}/*.tflock"]
      },
      {
        # the two addresses of the database, which are compared with the state; never the secret "app"
        Effect = "Allow"
        Action = "secretsmanager:GetSecretValue"
        Resource = [
          "arn:aws:secretsmanager:${var.region}:${local.account}:secret:cloudpilot/platform-*/db-*",
          "arn:aws:secretsmanager:${var.region}:${local.account}:secret:cloudpilot/platform-*/console-database-*",
        ]
      },
    ]
  })
}

# Applies a plan that a person approved. It can make roles only inside the boundary below, so the
# pipeline cannot give itself or anything else more than the platform needs.
resource "aws_iam_role" "apply" {
  name               = "cloudpilot-platform-apply"
  assume_role_policy = local.github["apply"]
}

resource "aws_iam_role_policy_attachment" "apply" {
  role       = aws_iam_role.apply.name
  policy_arn = "arn:aws:iam::aws:policy/PowerUserAccess"
}

resource "aws_iam_role_policy" "apply" {
  name = "roles-of-the-platform"
  role = aws_iam_role.apply.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Action    = ["iam:AttachRolePolicy", "iam:CreateRole", "iam:DeleteRolePolicy", "iam:DetachRolePolicy", "iam:PutRolePolicy"]
        Resource  = local.roles
        Condition = { StringEquals = { "iam:PermissionsBoundary" = aws_iam_policy.boundary.arn } }
      },
      {
        Effect = "Allow"
        Action = [
          "iam:DeleteRole", "iam:GetRole", "iam:GetRolePolicy", "iam:ListAttachedRolePolicies", "iam:ListInstanceProfilesForRole",
          "iam:ListRolePolicies", "iam:TagRole", "iam:UntagRole", "iam:UpdateAssumeRolePolicy", "iam:UpdateRole",
        ]
        Resource = local.roles
      },
      {
        Effect    = "Allow"
        Action    = "iam:PassRole"
        Resource  = local.roles
        Condition = { StringEquals = { "iam:PassedToService" = "ecs-tasks.amazonaws.com" } }
      },
    ]
  })
}

# The most any role of the platform can ever do.
resource "aws_iam_policy" "boundary" {
  name = "cloudpilot-platform-boundary"
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "sts:AssumeRole"
        Resource = [local.roles, "arn:aws:iam::*:role/cloudpilot-onboarding/CloudPilotDeployRole-*"]
      },
      {
        Effect   = "Allow"
        Action   = ["ecs:GetTaskProtection", "ecs:UpdateTaskProtection"]
        Resource = "arn:aws:ecs:${var.region}:${local.account}:task/cloudpilot-*/*"
      },
      {
        Effect   = "Allow"
        Action   = "secretsmanager:GetSecretValue"
        Resource = "arn:aws:secretsmanager:${var.region}:${local.account}:secret:cloudpilot/platform-*"
      },
      {
        Effect   = "Allow"
        Action   = ["ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = concat(values(aws_ecr_repository.this)[*].arn, ["arn:aws:logs:${var.region}:${local.account}:log-group:/cloudpilot/*"])
      },
      {
        Effect   = "Allow"
        Action   = "ecr:GetAuthorizationToken"
        Resource = "*"
      },
      {
        # add a seal, and nothing else: no reading, no deleting, no other time to keep it
        Effect   = "Allow"
        Action   = "s3:PutObject"
        Resource = "${aws_s3_bucket.seals.arn}/seals/*"
      },
      {
        Effect   = "Allow"
        Action   = ["kms:GetPublicKey", "kms:Sign"]
        Resource = [for name in var.server_keys : aws_kms_key.signing["servers-${name}"].arn]
      },
    ]
  })
}
