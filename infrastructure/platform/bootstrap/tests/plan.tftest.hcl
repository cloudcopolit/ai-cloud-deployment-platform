# Offline, with a mocked provider: who may do what before anything of the platform exists.

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "111122223333" }
  }
  mock_resource "aws_iam_openid_connect_provider" {
    defaults = { arn = "arn:aws:iam::111122223333:oidc-provider/token.actions.githubusercontent.com" }
  }
  mock_resource "aws_iam_policy" {
    defaults = { arn = "arn:aws:iam::111122223333:policy/cloudpilot-platform-boundary" }
  }
  mock_resource "aws_ecr_repository" {
    defaults = {
      arn            = "arn:aws:ecr:eu-central-1:111122223333:repository/cloudpilot-platform/api"
      repository_url = "111122223333.dkr.ecr.eu-central-1.amazonaws.com/cloudpilot-platform/api"
    }
  }
  mock_resource "aws_s3_bucket" {
    defaults = { arn = "arn:aws:s3:::cloudpilot-platform-state-111122223333" }
  }
}

variables {
  region = "eu-central-1"
}

run "only_this_repository_and_its_environments_get_in" {
  command = plan


  assert {
    condition = (
      jsondecode(aws_iam_role.apply.assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:sub"]
      == "repo:cloudcopolit/ai-cloud-deployment-platform:environment:platform-production"
    )
    error_message = "Only the environment with reviewers may apply."
  }
  assert {
    condition = alltrue([
      for statement in jsondecode(aws_iam_role_policy.apply.policy).Statement :
      !contains(flatten([statement.Action]), "iam:CreateRole") || statement.Condition.StringEquals["iam:PermissionsBoundary"] == aws_iam_policy.boundary.arn
    ])
    error_message = "The pipeline makes no role without the boundary."
  }
  assert {
    condition     = !strcontains(aws_iam_role_policy.plan.policy, "/app-")
    error_message = "Planning never reads the keys of other services."
  }
}

run "a_seal_stays_as_it_was_written" {
  command = plan

  assert {
    condition     = aws_s3_bucket.seals.object_lock_enabled && one(one(aws_s3_bucket_object_lock_configuration.seals.rule).default_retention).mode == "COMPLIANCE"
    error_message = "A seal that somebody can lift proves nothing."
  }
  assert {
    condition     = !strcontains(aws_iam_role_policy.apply.policy, "seals")
    error_message = "The pipeline cannot touch the seals."
  }
}
