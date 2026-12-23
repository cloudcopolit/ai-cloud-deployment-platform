output "github_variables" {
  description = "Repository variables of GitHub that the workflow \"Platform\" reads."
  value = {
    PLATFORM_REGION       = var.region
    PLATFORM_STATE_BUCKET = aws_s3_bucket.state.id
    PLATFORM_REGISTRY     = split("/", aws_ecr_repository.this["api"].repository_url)[0]
    PLATFORM_PLAN_ROLE    = aws_iam_role.plan.arn
    PLATFORM_APPLY_ROLE   = aws_iam_role.apply.arn
    PLATFORM_BOUNDARY     = aws_iam_policy.boundary.arn
    PLATFORM_APP_SECRET   = aws_secretsmanager_secret.app.arn
    PLATFORM_SEALS_BUCKET = aws_s3_bucket.seals.id
  }
}
