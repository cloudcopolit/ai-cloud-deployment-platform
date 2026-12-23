# Keys that sign and that nobody can read, not even whoever controls the process that uses them
# (ADR-079). They are made here and not with the platform, so the release workflow, which may do
# almost anything else in this account, cannot sign with them, change who may, or delete them.

locals {
  signing_keys = merge(
    {
      for name in var.server_keys : "servers-${name}" => {
        about  = "CloudPilot: orders for customers' servers"
        signer = "arn:aws:iam::${local.account}:role/cloudpilot-platform/cloudpilot-*-runner"
      }
    },
    {
      programs = {
        about  = "CloudPilot: releases of the programs for customers' machines"
        signer = "arn:aws:iam::${local.account}:role/${local.programs_role}"
      }
    },
  )
  programs_role = "cloudpilot-programs"
}

resource "aws_kms_key" "signing" {
  for_each                 = local.signing_keys
  description              = each.value.about
  key_usage                = "SIGN_VERIFY"
  customer_master_key_spec = "ECC_NIST_P384"
  deletion_window_in_days  = 30

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "TheAccountLooksAfterIt"
        Effect    = "Allow"
        Principal = { AWS = "arn:aws:iam::${local.account}:root" }
        Action = [
          "kms:CancelKeyDeletion", "kms:Describe*", "kms:DisableKey", "kms:EnableKey", "kms:Get*", "kms:List*",
          "kms:PutKeyPolicy", "kms:ScheduleKeyDeletion", "kms:TagResource", "kms:UntagResource", "kms:UpdateKeyDescription",
        ]
        Resource = "*"
      },
      {
        # and that role needs the permission in its own policy as well
        Sid       = "OneRoleSigns"
        Effect    = "Allow"
        Principal = { AWS = "arn:aws:iam::${local.account}:root" }
        Action    = "kms:Sign"
        Resource  = "*"
        Condition = {
          ArnLike      = { "aws:PrincipalArn" = each.value.signer }
          StringEquals = { "kms:SigningAlgorithm" = "ECDSA_SHA_384" }
        }
      },
      {
        Sid       = "NotTheReleaseWorkflow"
        Effect    = "Deny"
        Principal = { AWS = "arn:aws:iam::${local.account}:root" }
        NotAction = ["kms:Describe*", "kms:Get*", "kms:List*"]
        Resource  = "*"
        Condition = { ArnEquals = { "aws:PrincipalArn" = aws_iam_role.apply.arn } }
      },
    ]
  })
}

data "aws_kms_public_key" "programs" {
  key_id = aws_kms_key.signing["programs"].arn
}

# The workflow "Release the programs" signs what it built, and can do nothing else in AWS.
resource "aws_iam_role" "programs" {
  name               = local.programs_role
  assume_role_policy = local.github["programs"]
}

resource "aws_iam_role_policy" "programs" {
  name = "sign-releases"
  role = aws_iam_role.programs.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "kms:Sign"
      Resource = aws_kms_key.signing["programs"].arn
    }]
  })
}
