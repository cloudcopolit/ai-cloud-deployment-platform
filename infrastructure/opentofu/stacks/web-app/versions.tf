# One environment of one application: CloudFront, static files, services and workers on Fargate, and
# an optional database and cache. Values come from the approved deployment
# (cloudpilot.auto.tfvars.json); nothing here is written by a language model.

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

  # bucket, key, region and use_lockfile are passed at init (ADR-027)
  backend "s3" {}
}

# CloudFront tells its numbers in us-east-1, wherever the application runs.
provider "aws" {
  alias  = "edge"
  region = "us-east-1"

  default_tags {
    tags = merge(var.tags, {
      "cloudpilot:environment-id" = var.environment_id
      "cloudpilot:managed-by"     = "cloudpilot"
    })
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = merge(var.tags, {
      "cloudpilot:environment-id" = var.environment_id
      "cloudpilot:managed-by"     = "cloudpilot"
    })
  }
}
