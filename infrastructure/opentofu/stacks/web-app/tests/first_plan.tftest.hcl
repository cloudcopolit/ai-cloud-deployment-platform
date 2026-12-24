# The first plan of an environment, with the real provider and no account. Mocked providers know
# every value in advance; AWS tells most of them only after something was made. What is counted may
# not depend on those: the plan of a customer would stop with "Invalid count argument".

provider "aws" {
  region                      = "eu-west-1"
  access_key                  = "none"
  secret_key                  = "none"
  skip_credentials_validation = true
  skip_metadata_api_check     = true
  skip_requesting_account_id  = true
  skip_region_validation      = true
}

provider "aws" {
  alias                       = "edge"
  region                      = "us-east-1"
  access_key                  = "none"
  secret_key                  = "none"
  skip_credentials_validation = true
  skip_metadata_api_check     = true
  skip_requesting_account_id  = true
  skip_region_validation      = true
}

override_data {
  target = module.network.data.aws_availability_zones.available
  values = { names = ["eu-west-1a", "eu-west-1b", "eu-west-1c"] }
}

override_data {
  target = module.network.data.aws_ec2_managed_prefix_list.cloudfront
  values = { id = "pl-0000000000000000a" }
}

variables {
  environment_id           = "0b8f7f0e-0000-4000-8000-000000000001"
  name_prefix              = "cp-0b8f7f0e"
  region                   = "eu-west-1"
  permissions_boundary_arn = "arn:aws:iam::111122223333:policy/cloudpilot/boundary"
  services = {
    app = {
      image       = "111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/app@sha256:0000000000000000000000000000000000000000000000000000000000000000"
      port        = 3000
      path        = "/"
      health_path = "/healthz"
    }
  }
}

run "one_service" {
  command = plan
}

run "everything_there_is" {
  command = plan

  variables {
    services = {
      web = {
        image       = "111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/web@sha256:0000000000000000000000000000000000000000000000000000000000000000"
        port        = 3000
        path        = "/"
        health_path = "/healthz"
        min_tasks   = 2
        max_tasks   = 6
      }
      api = {
        image       = "111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/api@sha256:0000000000000000000000000000000000000000000000000000000000000000"
        port        = 8000
        path        = "/api"
        health_path = "/healthz"
      }
      jobs = {
        image   = "111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/api@sha256:0000000000000000000000000000000000000000000000000000000000000000"
        command = ["celery", "worker"]
      }
    }
    allowed_cidrs = ["203.0.113.7/32"]
    environment   = { LOG_LEVEL = "info", HOSTS = "{{APP_HOST}}", PG_PASSWORD = "{{DB_PASSWORD}}" }
    app_secret = {
      arn        = "arn:aws:secretsmanager:eu-west-1:111122223333:secret:cloudpilot/x/app-AbCdEf"
      version_id = "11111111-1111-1111-1111-111111111111"
      names      = ["JWT_SECRET"]
    }
    database = {
      engine         = "postgres"
      engine_version = "17"
      instance_class = "db.t4g.micro"
      storage_gb     = 20
      max_storage_gb = 100
      multi_az       = false
      backup_days    = 1
      final_snapshot = false
      require_tls    = false
    }
    cache  = { node_type = "cache.t4g.micro", standby = false }
    alarms = { endpoint = "https://api.example.com/webhooks/aws-alarms", cpu_percent = 80, memory_percent = 90, errors_percent = 5 }
  }

  assert {
    condition     = length(module.alarms) == 1 && length(module.edge_alarms) == 1
    error_message = "Asked for, so they are there from the first plan."
  }
}

run "a_database_and_nothing_secret_of_ones_own" {
  command = plan

  variables {
    database = {
      engine         = "mysql"
      engine_version = "8.4"
      instance_class = "db.t4g.micro"
      storage_gb     = 20
      max_storage_gb = 20
      multi_az       = false
      backup_days    = 0
      final_snapshot = false
      require_tls    = false
    }
  }
}
