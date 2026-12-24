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

run "many_containers" {
  command = plan

  variables {
    one_way_out    = true
    random_secrets = ["QUEUE_PASSWORD"]
    buckets        = { files = { public = true }, papers = { public = false } }
    services = {
      gateway = {
        image       = "111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/app@sha256:0000000000000000000000000000000000000000000000000000000000000000"
        wired       = true
        port        = 3000
        path        = "/"
        health_path = "/health"
        seen_as     = "api-gateway"
        ports       = { "80" = 3000 }
        environment = { ORDERS_URL = "http://orders:3006", CORS_ORIGINS = "{{APP_URL}}", CONSOLE = "{{URL_CONSOLE}}" }
      }
      console = {
        image       = "111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/app@sha256:0000000000000000000000000000000000000000000000000000000000000000"
        wired       = true
        port        = 8080
        path        = "/"
        own_address = true
        seen_as     = "console"
        ports       = { "8080" = 8080 }
      }
      orders = {
        image          = "111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/app@sha256:0000000000000000000000000000000000000000000000000000000000000000"
        wired          = true
        port           = 3006
        seen_as        = "orders"
        ports          = { "3006" = 3006 }
        health_command = ["CMD", "wget", "-q", "http://localhost:3006/ready"]
        environment = {
          DATABASE_URL = "postgres://{{DB_USER}}:{{DB_PASSWORD}}@{{DB_HOST}}:{{DB_PORT}}/orders"
          QUEUE_URL    = "amqp://app:{{RANDOM_QUEUE_PASSWORD}}@queue:5672"
          CACHE_URL    = "redis://{{REDIS_HOST}}:{{REDIS_PORT}}"
          BUCKET       = "{{BUCKET_FILES}}"
          MEDIA        = "{{BUCKET_FILES_URL}}"
          MODE         = "a {{gap}} that nobody knows"
        }
        secrets = { JWT_SECRET = "JWT_SECRET" }
        folders = { uploads = "/data/uploads" }
      }
      queue = {
        image       = "111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/queue@sha256:0000000000000000000000000000000000000000000000000000000000000000"
        wired       = true
        port        = 5672
        seen_as     = "queue"
        ports       = { "5672" = 5672 }
        environment = { DEFAULT_PASS = "{{RANDOM_QUEUE_PASSWORD}}" }
      }
      migrate = {
        image       = "111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/app@sha256:0000000000000000000000000000000000000000000000000000000000000000"
        wired       = true
        job         = true
        entrypoint  = ["sh", "-c"]
        command     = ["migrate"]
        environment = { DATABASE_URL = "postgres://{{DB_USER}}:{{DB_PASSWORD}}@{{DB_HOST}}:{{DB_PORT}}/orders" }
      }
    }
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
      max_storage_gb = 50
      multi_az       = false
      backup_days    = 0
      final_snapshot = false
      require_tls    = false
    }
    cache = { node_type = "cache.t4g.micro", standby = false }
  }
}
