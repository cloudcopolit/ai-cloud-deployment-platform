output "github_variables" {
  description = "Repository variables of GitHub that the workflows \"Platform\" and \"Release the programs\" read."
  value = {
    PLATFORM_REGION       = var.region
    PLATFORM_STATE_BUCKET = aws_s3_bucket.state.id
    PLATFORM_REGISTRY     = split("/", aws_ecr_repository.this["api"].repository_url)[0]
    PLATFORM_PLAN_ROLE    = aws_iam_role.plan.arn
    PLATFORM_APPLY_ROLE   = aws_iam_role.apply.arn
    PLATFORM_BOUNDARY     = aws_iam_policy.boundary.arn
    PLATFORM_APP_SECRET   = aws_secretsmanager_secret.app.arn
    PLATFORM_SEALS_BUCKET = aws_s3_bucket.seals.id
    PLATFORM_SERVER_KEYS  = join(",", [for name in var.server_keys : aws_kms_key.signing["servers-${name}"].arn])
    PROGRAMS_ROLE         = aws_iam_role.programs.arn
    PROGRAMS_KEY          = aws_kms_key.signing["programs"].arn
    PROGRAMS_PUBLIC_KEY   = data.aws_kms_public_key.programs.public_key
  }
}
