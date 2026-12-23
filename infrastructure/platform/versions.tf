# CloudPilot itself on AWS (ADR-060): the site, the API, the workers, the runners and the operations
# console on Fargate behind CloudFront. Applied by the "Platform" workflow after a person approved
# the plan; see RUNBOOK.md.

terraform {
  required_version = "~> 1.10.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 5.100.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "= 3.9.1"
    }
  }

  # bucket and key are passed at init; ./bootstrap makes the bucket
  backend "s3" {
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = local.tags
  }
}

# firewalls of CloudFront live there
provider "aws" {
  alias  = "global"
  region = "us-east-1"

  default_tags {
    tags = local.tags
  }
}

locals {
  tags = {
    "cloudpilot:stack" = "platform"
    "cloudpilot:stage" = var.stage
  }
}
