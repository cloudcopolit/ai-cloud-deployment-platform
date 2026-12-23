# One web application in one environment: CloudFront, load balancer, Fargate service and an
# optional PostgreSQL or MySQL database. Values come from the approved deployment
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

provider "aws" {
  region = var.region

  default_tags {
    tags = merge(var.tags, {
      "cloudpilot:environment-id" = var.environment_id
      "cloudpilot:managed-by"     = "cloudpilot"
    })
  }
}
