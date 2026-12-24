locals {
  trust_ecs_tasks = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
  secret_arns = concat(
    [for secret in [var.database_secret, var.app_secret] : secret.arn if secret != null],
    var.more_secrets ? [var.wiring_secret_arn] : [],
  )
  use_buckets = { for name, service in var.services : name => service if length(service.buckets) > 0 }
}

# Used by ECS itself to pull the image, write logs and read this environment's secrets.
resource "aws_iam_role" "execution" {
  name                 = "${var.name_prefix}-exec"
  path                 = "/cloudpilot/"
  permissions_boundary = var.permissions_boundary_arn
  assume_role_policy   = local.trust_ecs_tasks
}

resource "aws_iam_role_policy_attachment" "execution" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy" "execution_secrets" {
  count = length(local.secrets) > 0 || var.more_secrets ? 1 : 0
  name  = "read-environment-secrets"
  role  = aws_iam_role.execution.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "secretsmanager:GetSecretValue"
      Resource = local.secret_arns
    }]
  })
}

# The application's own identity. It can do nothing until the customer grants it something.
resource "aws_iam_role" "task" {
  name                 = "${var.name_prefix}-task"
  path                 = "/cloudpilot/"
  permissions_boundary = var.permissions_boundary_arn
  assume_role_policy   = local.trust_ecs_tasks
}

# A container that uses buckets has an identity of its own, which may use those and no other.
resource "aws_iam_role" "with_buckets" {
  for_each             = local.use_buckets
  name                 = "${var.name_prefix}-${each.key}"
  path                 = "/cloudpilot/"
  permissions_boundary = var.permissions_boundary_arn
  assume_role_policy   = local.trust_ecs_tasks
}

resource "aws_iam_role_policy" "buckets" {
  for_each = local.use_buckets
  name     = "use-its-buckets"
  role     = aws_iam_role.with_buckets[each.key].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["s3:ListBucket", "s3:GetBucketLocation", "s3:ListBucketMultipartUploads"]
        Resource = each.value.buckets
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:PutObjectAcl", "s3:AbortMultipartUpload", "s3:ListMultipartUploadParts"]
        Resource = [for arn in each.value.buckets : "${arn}/*"]
      },
    ]
  })
}
