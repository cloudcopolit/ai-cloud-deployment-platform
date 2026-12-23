# Offline, with mocked providers: what the platform is made of, and what may never change by
# accident.

mock_provider "aws" {
  mock_data "aws_availability_zones" {
    defaults = { names = ["eu-central-1a", "eu-central-1b", "eu-central-1c"] }
  }
  mock_data "aws_caller_identity" {
    defaults = { account_id = "111122223333" }
  }
  mock_data "aws_ec2_managed_prefix_list" {
    defaults = { id = "pl-0000000000000000a" }
  }
  mock_data "aws_kms_public_key" {
    defaults = { public_key = "MFkw" }
  }
  mock_resource "aws_lb" {
    defaults = {
      arn      = "arn:aws:elasticloadbalancing:eu-central-1:111122223333:loadbalancer/net/cloudpilot/0"
      dns_name = "nlb.example.internal"
    }
  }
  mock_resource "aws_lb_target_group" {
    defaults = { arn = "arn:aws:elasticloadbalancing:eu-central-1:111122223333:targetgroup/one/0" }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::111122223333:role/cloudpilot-platform/one" }
  }
  mock_resource "aws_cloudfront_function" {
    defaults = { arn = "arn:aws:cloudfront::111122223333:function/one" }
  }
  mock_resource "aws_cloudfront_distribution" {
    defaults = { domain_name = "d111111abcdef8.cloudfront.net" }
  }
  mock_resource "aws_secretsmanager_secret" {
    defaults = { arn = "arn:aws:secretsmanager:eu-central-1:111122223333:secret:one" }
  }
  mock_resource "aws_secretsmanager_secret_version" {
    defaults = { arn = "arn:aws:secretsmanager:eu-central-1:111122223333:secret:console" }
  }
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:eu-central-1:111122223333:alarms" }
  }
  mock_resource "aws_ecs_cluster" {
    defaults = { arn = "arn:aws:ecs:eu-central-1:111122223333:cluster/cloudpilot-production" }
  }
  mock_resource "aws_ecs_task_definition" {
    defaults = { arn = "arn:aws:ecs:eu-central-1:111122223333:task-definition/one:1" }
  }
  mock_resource "aws_eip" {
    defaults = { public_ip = "203.0.113.10" }
  }
}

mock_provider "aws" {
  alias = "global"

  mock_resource "aws_wafv2_web_acl" {
    defaults = { arn = "arn:aws:wafv2:us-east-1:111122223333:global/webacl/one/0" }
  }
}

mock_provider "random" {}

variables {
  region                   = "eu-central-1"
  staff_addresses          = ["198.51.100.7/32"]
  staff_github_org         = "cloudpilot-staff"
  alarm_email              = "alarms@example.com"
  monthly_budget_usd       = 500
  app_secret_arn           = "arn:aws:secretsmanager:eu-central-1:111122223333:secret:app"
  permissions_boundary_arn = "arn:aws:iam::111122223333:policy/cloudpilot-platform-boundary"
  server_keys              = ["arn:aws:kms:eu-central-1:111122223333:key/2a2a2a2a-0000-4000-8000-000000000002", "arn:aws:kms:eu-central-1:111122223333:key/1a1a1a1a-0000-4000-8000-000000000001"]
  images = {
    api      = "r/api@sha256:0000000000000000000000000000000000000000000000000000000000000000"
    runner   = "r/runner@sha256:0000000000000000000000000000000000000000000000000000000000000000"
    frontend = "r/frontend@sha256:0000000000000000000000000000000000000000000000000000000000000000"
    ops      = "r/ops@sha256:0000000000000000000000000000000000000000000000000000000000000000"
    proxy    = "r/proxy@sha256:0000000000000000000000000000000000000000000000000000000000000000"
  }
}

run "each_process_gets_its_own_secrets_and_no_others" {
  command = plan

  assert {
    condition     = [for name, service in local.services : name if contains(keys(service.environment), "AGENT_SIGNING_KEY")] == ["runner"]
    error_message = "Only the runner is told which key signs orders for customers' servers."
  }
  assert {
    condition     = [for name, statements in local.task_permissions : name if strcontains(jsonencode(statements), "kms:Sign")] == ["runner"]
    error_message = "Customers' servers obey this key: only the runner may use it."
  }
  assert {
    condition     = local.services["api"].environment["AGENT_SIGNING_PUBLIC_KEY"] == "MFkw"
    error_message = "Servers that join are told the public half of the newest key."
  }
  assert {
    condition     = length(local.services["frontend"].secrets) + length(local.services["ops"].secrets) + length(local.services["proxy"].secrets) == 0
    error_message = "What faces the internet holds no secret."
  }
  assert {
    condition     = local.services["ops-api"].secrets["DATABASE_URL"] != local.services["api"].secrets["DATABASE_URL"]
    error_message = "The console works with its own database role."
  }
  assert {
    condition     = length(setintersection(keys(local.services["worker"].secrets), ["GITHUB_CLIENT_SECRET", "GITHUB_WEBHOOK_SECRET"])) == 0
    error_message = "The worker signs nobody in."
  }
  assert {
    condition = alltrue([
      for name, service in local.services : length(setintersection(keys(service.environment), keys(service.secrets))) == 0
    ])
    error_message = "ECS refuses a name that is both a setting and a secret."
  }
}

run "only_two_processes_have_an_identity_in_aws" {
  command = plan

  assert {
    condition     = keys(aws_iam_role.task) == ["api", "runner"]
    error_message = "The worker reads the internet, so it has no identity in AWS."
  }
  assert {
    condition = alltrue([
      for role in concat(values(aws_iam_role.task), [aws_iam_role.platform, aws_iam_role.execution]) :
      role.permissions_boundary == var.permissions_boundary_arn
    ])
    error_message = "Every role has the boundary."
  }
  assert {
    condition     = jsondecode(aws_iam_role_policy.platform.policy).Statement[0].Resource == "arn:aws:iam::*:role/cloudpilot-onboarding/CloudPilotDeployRole-*"
    error_message = "The platform's role opens nothing but roles that customers made for it."
  }
}

run "the_runner_may_add_seals_and_nothing_else" {
  command = plan

  variables {
    seals_bucket = "cloudpilot-platform-seals-111122223333"
  }

  assert {
    condition = [
      for statement in jsondecode(aws_iam_role_policy.task["runner"].policy).Statement : statement.Action
      if strcontains(jsonencode(statement.Resource), "seals")
    ] == ["s3:PutObject"]
    error_message = "Whoever controls the runner must not be able to take a seal away."
  }
  assert {
    condition     = !strcontains(aws_iam_role_policy.task["api"].policy, "s3:")
    error_message = "The API has nothing to do with seals."
  }
  assert {
    condition     = length(aws_cloudwatch_metric_alarm.not_sealed) == 1
    error_message = "A day without a seal is noticed."
  }
}

run "the_runner_reaches_aws_only_through_the_proxy" {
  command = plan

  assert {
    condition     = !contains(keys(aws_vpc_security_group_egress_rule.service_to_internet), "runner")
    error_message = "The runner has no way to the internet."
  }
  assert {
    condition     = keys(local.call_rules) == ["frontend/api", "ops/ops-api", "runner/proxy"]
    error_message = "Nobody else talks to anybody."
  }
  assert {
    condition     = local.services["runner"].environment["HTTPS_PROXY"] == "http://nlb.example.internal:8005"
    error_message = "It is told where the proxy is."
  }
  assert {
    condition     = aws_vpc_security_group_ingress_rule.balancer_from_cloudfront.to_port == 8003
    error_message = "CloudFront cannot open the console's API or the proxy."
  }
}

run "addresses_belong_together" {
  command = plan

  assert {
    condition     = local.services["api"].environment["API_URL"] == "https://d111111abcdef8.cloudfront.net/api"
    error_message = "Site and API share one address, so the cookie belongs to one site."
  }
  assert {
    condition     = module.site.paths == [{ pattern = "/api/*", service = "api" }, { pattern = "/api", service = "api" }]
    error_message = "Everything but /api is the site."
  }
  assert {
    condition     = local.services["worker"].environment["PLATFORM_EGRESS_CIDRS"] == "203.0.113.10/32"
    error_message = "Private environments let this address in."
  }
}

run "every_queue_and_process_has_an_alarm" {
  command = plan

  assert {
    condition = alltrue([
      for name in ["api-silent", "worker-silent", "runner-silent", "ops-api-silent"] :
      aws_cloudwatch_metric_alarm.single[name].treat_missing_data == "breaching"
    ])
    error_message = "Silence is an alarm."
  }
  assert {
    condition     = aws_cloudwatch_metric_alarm.single["api-slow"].extended_statistic == "p95" && aws_cloudwatch_metric_alarm.single["api-slow"].statistic == null
    error_message = "A percentile is not a plain statistic."
  }
  assert {
    condition     = keys(aws_appautoscaling_policy.jobs) == ["runner", "worker"] && keys(aws_appautoscaling_policy.cpu) == ["api", "frontend"]
    error_message = "Workers and runners follow their jobs, the site and the API their processors."
  }
}

run "more_connections_than_the_database_has_are_refused" {
  command = plan

  variables {
    sizes = { api = { max_tasks = 40 } }
  }

  expect_failures = [output.url]
}

run "a_tag_is_not_an_image" {
  command = plan

  variables {
    images = { api = "r/api:latest", runner = "r/runner:latest", frontend = "r/f:latest", ops = "r/o:latest", proxy = "r/p:latest" }
  }

  expect_failures = [var.images]
}

run "secrets_do_not_belong_into_settings" {
  command = plan

  variables {
    settings = { ANTHROPIC_API_KEY = "x" }
  }

  expect_failures = [var.settings]
}

run "the_console_is_never_open_to_everybody" {
  command = plan

  variables {
    staff_addresses = ["0.0.0.0/0"]
  }

  expect_failures = [var.staff_addresses]
}
