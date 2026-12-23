# Made once by an administrator, before the first release: where the state and the images live, and
# the two identities GitHub Actions works with. No key of AWS is ever stored in GitHub.

terraform {
  required_version = "~> 1.10.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 5.100.0"
    }
  }

  # the first apply runs with -backend=false; then `tofu init -migrate-state` moves the state into
  # the bucket this makes
  backend "s3" {
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = { "cloudpilot:stack" = "platform-bootstrap" }
  }
}
