locals {
  trust_ecs_tasks = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = { StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.this.account_id } }
    }]
  })
  # the API checks connections and accepts uploads; the runner plans, builds and applies
  task_permissions = {
    api = [{
      Effect   = "Allow"
      Action   = "sts:AssumeRole"
      Resource = aws_iam_role.platform.arn
    }]
    runner = concat([
      {
        Effect   = "Allow"
        Action   = "sts:AssumeRole"
        Resource = aws_iam_role.platform.arn
      },
      {
        # says "do not stop me now" about itself (backend/app/deploy/protection.py)
        Effect    = "Allow"
        Action    = ["ecs:GetTaskProtection", "ecs:UpdateTaskProtection"]
        Resource  = "arn:aws:ecs:${var.region}:${data.aws_caller_identity.this.account_id}:task/${local.name}/*"
        Condition = { ArnEquals = { "ecs:cluster" = aws_ecs_cluster.this.arn } }
      },
      ], var.seals_bucket == null ? [] : [{
        # adds the daily seal of the activity logs (backend/app/deploy/sealing.py); the bucket keeps it
        Effect   = "Allow"
        Action   = "s3:PutObject"
        Resource = "arn:aws:s3:::${var.seals_bucket}/seals/*"
        }], length(var.server_keys) == 0 ? [] : [{
        # customers' servers obey these keys: only the runner may use them, and nobody can read them
        Effect   = "Allow"
        Action   = ["kms:GetPublicKey", "kms:Sign"]
        Resource = var.server_keys
    }])
  }
}

data "aws_caller_identity" "this" {}

data "aws_kms_public_key" "servers" {
  count  = length(var.server_keys) == 0 ? 0 : 1
  key_id = var.server_keys[0]
}

# ECS itself: pull images, read the secrets above, write logs. No container can use it.
resource "aws_iam_role" "execution" {
  name                 = "${local.name}-execution"
  path                 = "/cloudpilot-platform/"
  assume_role_policy   = local.trust_ecs_tasks
  permissions_boundary = var.permissions_boundary_arn
}

resource "aws_iam_role_policy_attachment" "execution" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy" "execution" {
  name = "read-secrets"
  role = aws_iam_role.execution.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = "secretsmanager:GetSecretValue"
      Resource = [
        module.database.secret_arn,
        aws_secretsmanager_secret.console_database.arn,
        var.app_secret_arn,
      ]
    }]
  })
}

resource "aws_iam_role" "task" {
  for_each             = toset(["api", "runner"]) # the only two with an identity in AWS
  name                 = "${local.name}-${each.value}"
  path                 = "/cloudpilot-platform/"
  assume_role_policy   = local.trust_ecs_tasks
  permissions_boundary = var.permissions_boundary_arn
}

resource "aws_iam_role_policy" "task" {
  for_each = aws_iam_role.task
  name     = "work"
  role     = each.value.id
  policy   = jsonencode({ Version = "2012-10-17", Statement = local.task_permissions[each.key] })
}

# What customers trust: the onboarding stack names this one role. All it can do is become the role
# that a customer made for CloudPilot. The external id is not demanded here on purpose: CloudPilot
# also tries without one, to be sure that the customer's role refuses that (backend/app/deploy/aws.py).
resource "aws_iam_role" "platform" {
  name                 = local.name
  path                 = "/cloudpilot-platform/"
  permissions_boundary = var.permissions_boundary_arn
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { AWS = values(aws_iam_role.task)[*].arn }
      Action    = "sts:AssumeRole"
    }]
  })

  lifecycle {
    # AWS stores the role's id in the customers' roles: a new one with the same name is a stranger
    prevent_destroy = true
  }
}

resource "aws_iam_role_policy" "platform" {
  name = "enter-accounts-of-customers"
  role = aws_iam_role.platform.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "sts:AssumeRole"
      Resource = "arn:aws:iam::*:role/cloudpilot-onboarding/CloudPilotDeployRole-*"
    }]
  })
}
