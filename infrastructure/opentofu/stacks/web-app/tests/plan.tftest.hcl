# Runs offline with mocked providers: what the stack creates for each choice the customer has.

mock_provider "aws" {
  mock_data "aws_availability_zones" {
    defaults = { names = ["eu-west-1a", "eu-west-1b", "eu-west-1c"] }
  }
  mock_data "aws_ec2_managed_prefix_list" {
    defaults = { id = "pl-0000000000000000a" }
  }
  mock_resource "aws_lb" {
    defaults = {
      arn      = "arn:aws:elasticloadbalancing:eu-west-1:111122223333:loadbalancer/net/app/0"
      dns_name = "app.elb.eu-west-1.amazonaws.com"
    }
  }
  mock_resource "aws_lb_target_group" {
    defaults = { arn = "arn:aws:elasticloadbalancing:eu-west-1:111122223333:targetgroup/app/0" }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::111122223333:role/cloudpilot/app" }
  }
  mock_resource "aws_cloudfront_function" {
    defaults = { arn = "arn:aws:cloudfront::111122223333:function/access" }
  }
}

mock_provider "random" {}

variables {
  environment_id           = "0b8f7f0e-0000-4000-8000-000000000001"
  name_prefix              = "cp-0b8f7f0e"
  region                   = "eu-west-1"
  permissions_boundary_arn = "arn:aws:iam::111122223333:policy/cloudpilot/boundary"
  image                    = "111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/app@sha256:0000000000000000000000000000000000000000000000000000000000000000"
  container_port           = 3000
  health_path              = "/healthz"
}

run "smallest_public_app_without_a_database" {
  command = plan

  assert {
    condition     = length(module.database) == 0 && length(module.network.database_security_group_id[*]) == 0
    error_message = "No database resources without a database."
  }
  assert {
    condition     = length(module.edge.access_function_names) == 0
    error_message = "A public application has no access list."
  }
  assert {
    condition     = module.service.autoscaled == false
    error_message = "One task is a fixed size."
  }
}

run "postgres_with_every_production_choice" {
  command = plan

  variables {
    min_tasks     = 2
    max_tasks     = 6
    allowed_cidrs = ["203.0.113.7/32"]
    egress_ports  = [587, 443]
    environment   = { LOG_LEVEL = "info" }
    app_secret = {
      arn        = "arn:aws:secretsmanager:eu-west-1:111122223333:secret:cloudpilot/x/app-AbCdEf"
      version_id = "11111111-1111-1111-1111-111111111111"
      names      = ["JWT_SECRET"]
    }
    database = {
      engine         = "postgres"
      engine_version = "17"
      instance_class = "db.t4g.small"
      storage_gb     = 20
      max_storage_gb = 100
      multi_az       = true
      backup_days    = 7
      final_snapshot = true
      require_tls    = true
    }
    domain = {
      name            = "app.example.com"
      certificate_arn = "arn:aws:acm:us-east-1:111122223333:certificate/11111111-1111-1111-1111-111111111111"
    }
  }

  assert {
    condition     = output.url == "https://app.example.com"
    error_message = "The customer's domain is the address."
  }
  assert {
    condition     = length(module.edge.access_function_names) == 1
    error_message = "A private environment has an access list."
  }
  assert {
    condition     = module.service.autoscaled
    error_message = "Different minimum and maximum mean autoscaling."
  }
  assert {
    condition     = toset(module.network.outbound_ports) == toset(["443", "587"])
    error_message = "HTTPS plus the listed ports, without duplicates."
  }
}

run "mysql" {
  command = plan

  variables {
    database = {
      engine         = "mysql"
      engine_version = "8.4"
      instance_class = "db.t4g.micro"
      storage_gb     = 20
      max_storage_gb = 50
      multi_az       = false
      backup_days    = 0
      final_snapshot = false
      require_tls    = false
    }
  }

  assert {
    condition     = length(module.database) == 1
    error_message = "A database module for MySQL."
  }
}

run "an_image_must_be_pinned" {
  command = plan
  variables {
    image = "nginx:latest"
  }
  expect_failures = [var.image]
}

run "open_to_everyone_is_an_empty_list_not_a_range" {
  command = plan
  variables {
    allowed_cidrs = ["0.0.0.0/0"]
  }
  expect_failures = [var.allowed_cidrs]
}

run "unknown_engines_are_refused" {
  command = plan
  variables {
    database = {
      engine         = "oracle"
      engine_version = "19"
      instance_class = "db.t4g.micro"
      storage_gb     = 20
      max_storage_gb = 50
      multi_az       = false
      backup_days    = 0
      final_snapshot = false
      require_tls    = false
    }
  }
  expect_failures = [var.database]
}
