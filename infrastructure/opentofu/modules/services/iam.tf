locals {
  trust_ecs_tasks = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
  secret_arns = [for secret in [var.database_secret, var.app_secret] : secret.arn if secret != null]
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
  count = length(local.secrets) > 0 ? 1 : 0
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
