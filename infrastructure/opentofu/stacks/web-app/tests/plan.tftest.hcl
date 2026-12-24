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
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:eu-west-1:111122223333:cp-0b8f7f0e-alarms" }
  }
  mock_resource "aws_cloudfront_function" {
    defaults = { arn = "arn:aws:cloudfront::111122223333:function/access" }
  }
  mock_resource "aws_cloudfront_distribution" {
    defaults = { domain_name = "d111111abcdef8.cloudfront.net" }
  }
}

mock_provider "aws" {
  alias = "edge"
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:us-east-1:111122223333:cp-0b8f7f0e-alarms" }
  }
}

mock_provider "random" {}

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

run "smallest_public_app_without_a_database" {
  command = plan

  assert {
    condition     = length(module.database) == 0 && module.network[0].database_security_group_id == null
    error_message = "No database resources without a database."
  }
  assert {
    condition     = length(module.edge.function_names) == 0 && length(module.edge.paths) == 0
    error_message = "A public application with one service needs no function and no path rules."
  }
  assert {
    condition     = length(module.alarms) == 0 && length(module.edge_alarms) == 0
    error_message = "Alarms cost money: none without asking for them."
  }
  assert {
    condition     = output.services["app"].autoscaled == false
    error_message = "One task is a fixed size."
  }
}

run "postgres_with_every_production_choice" {
  command = plan

  variables {
    services = {
      app = {
        image       = "111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/app@sha256:0000000000000000000000000000000000000000000000000000000000000000"
        port        = 3000
        path        = "/"
        health_path = "/healthz"
        min_tasks   = 2
        max_tasks   = 6
      }
    }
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
    condition     = length(module.edge.function_names) == 1
    error_message = "A private environment has an access list."
  }
  assert {
    condition     = output.services["app"].autoscaled
    error_message = "Different minimum and maximum mean autoscaling."
  }
  assert {
    condition     = toset(module.network[0].outbound_ports) == toset(["443", "587"])
    error_message = "HTTPS plus the listed ports, without duplicates."
  }
}

run "a_value_may_name_what_only_the_stack_knows" {
  command = apply

  variables {
    environment = {
      SITE         = "{{APP_URL}}/start"
      HOSTS        = "localhost,{{APP_HOST}}"
      JDBC         = "jdbc:postgresql://{{DB_HOST}}:{{DB_PORT}}/{{DB_NAME}}"
      PG_PASSWORD  = "{{DB_PASSWORD}}"
      LITERAL      = "{{ name }} {{NOBODY_KNOWS}} $${x} %%{y} {{"
      DATABASE_URL = "mine"
    }
    database = {
      engine         = "postgres"
      engine_version = "17"
      instance_class = "db.t4g.micro"
      storage_gb     = 20
      max_storage_gb = 20
      multi_az       = false
      backup_days    = 0
      final_snapshot = false
      require_tls    = false
    }
  }

  assert {
    condition = (
      local.shared.SITE == "https://d111111abcdef8.cloudfront.net/start" &&
      local.shared.HOSTS == "localhost,d111111abcdef8.cloudfront.net" &&
      local.shared.JDBC == "jdbc:postgresql://${module.database[0].environment.DB_HOST}:${module.database[0].environment.DB_PORT}/${module.database[0].environment.DB_NAME}"
    )
    error_message = "Names between braces become what they stand for."
  }
  assert {
    condition     = local.shared.LITERAL == "{{ name }} {{NOBODY_KNOWS}} $${x} %%{y} {{"
    error_message = "Everything else stays as the customer wrote it."
  }
  assert {
    condition     = !contains(keys(local.shared), "PG_PASSWORD") && toset(module.services[0].secret_names) == toset(["DATABASE_URL", "DB_PASSWORD", "PG_PASSWORD"])
    error_message = "The password goes from Secrets Manager to the container, never through a plain value."
  }
}

run "a_guessed_home_page_may_be_missing" {
  command = plan

  variables {
    services = {
      app = {
        image        = "111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/app@sha256:0000000000000000000000000000000000000000000000000000000000000000"
        port         = 3000
        path         = "/"
        health_known = false
      }
    }
  }

  assert {
    condition     = output.health_known == false
    error_message = "CloudPilot has to know that 404 is an answer there."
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

run "a_site_on_its_own_needs_no_network" {
  command = plan

  variables {
    services = {}
    site     = { bucket = "cloudpilot-sites-111122223333-0b8f7f0e", release = "0123456789abcdef", spa = false }
  }

  assert {
    condition     = length(module.network) + length(module.balancer) + length(module.services) == 0
    error_message = "Files need neither a network nor a server."
  }
  assert {
    condition     = length(module.edge.function_names) == 1
    error_message = "A function turns addresses into files."
  }
}

run "site_api_worker_and_cache" {
  command = plan

  variables {
    services = {
      api = {
        image      = "111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/api@sha256:0000000000000000000000000000000000000000000000000000000000000000"
        port       = 8000
        path       = "/api"
        strip_path = true
      }
      admin = {
        image = "111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/admin@sha256:0000000000000000000000000000000000000000000000000000000000000000"
        port  = 8000
        path  = "/api/admin"
      }
      mailer = {
        image = "111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/mailer@sha256:0000000000000000000000000000000000000000000000000000000000000000"
        port  = 9000
      }
      worker = {
        image   = "111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/api@sha256:0000000000000000000000000000000000000000000000000000000000000000"
        command = ["celery", "-A", "app", "worker"]
      }
    }
    site  = { bucket = "cloudpilot-sites-111122223333-0b8f7f0e", release = "0123456789abcdef", spa = true }
    cache = { node_type = "cache.t4g.micro", standby = false }
  }

  assert {
    condition     = join(" ", [for path in module.edge.paths : path.pattern]) == "/api/admin/* /api/admin /api/* /api"
    error_message = "The most specific path comes first."
  }
  assert {
    condition     = toset(keys(output.services)) == toset(["admin", "api", "mailer", "worker"])
    error_message = "Every container is a service, workers included."
  }
  assert {
    condition     = length(module.edge.function_names) == 2
    error_message = "One function for the site and one that removes /api."
  }
  assert {
    condition     = length(module.cache) == 1 && module.network[0].cache_security_group_id != null
    error_message = "The cache has a security group of its own."
  }
}

run "an_image_must_be_pinned" {
  command = plan
  variables {
    services = { app = { image = "nginx:latest", port = 80, path = "/" } }
  }
  expect_failures = [var.services]
}

run "something_must_answer_the_home_page" {
  command = plan
  variables {
    services = {
      api = {
        image = "111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/api@sha256:0000000000000000000000000000000000000000000000000000000000000000"
        port  = 8000
        path  = "/api"
      }
    }
  }
  expect_failures = [var.site]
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

run "alarms_for_everything_there_is" {
  command = apply

  variables {
    alarms = { endpoint = "https://api.example.com/webhooks/aws-alarms", cpu_percent = 80, memory_percent = 90, errors_percent = 5 }
    database = {
      engine         = "postgres"
      engine_version = "17"
      instance_class = "db.t4g.micro"
      storage_gb     = 20
      max_storage_gb = 20
      multi_az       = false
      backup_days    = 1
      final_snapshot = false
      require_tls    = false
    }
    cache = { node_type = "cache.t4g.micro", standby = false }
  }

  assert {
    condition = toset(module.alarms[0].names) == toset([
      "cp-0b8f7f0e-cpu-app", "cp-0b8f7f0e-memory-app", "cp-0b8f7f0e-cpu-database",
      "cp-0b8f7f0e-storage-database", "cp-0b8f7f0e-memory-cache",
    ])
    error_message = "Every part has its alarms, with names CloudPilot can read."
  }
  assert {
    condition     = one(module.edge_alarms).names == ["cp-0b8f7f0e-errors-site"] && startswith(one(module.edge_alarms).topic_arn, "arn:aws:sns:us-east-1:")
    error_message = "Errors are watched where CloudFront tells them."
  }
}

run "one_topic_in_the_region_of_cloudfront" {
  command = plan

  variables {
    region = "us-east-1"
    alarms = { endpoint = "https://api.example.com/webhooks/aws-alarms", cpu_percent = 80, memory_percent = 90, errors_percent = 5 }
  }

  assert {
    condition     = length(module.edge_alarms) == 0 && contains(module.alarms[0].names, "cp-0b8f7f0e-errors-site")
    error_message = "Two topics with one name cannot exist in one region."
  }
}

run "many_containers" {
  command = apply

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

  assert {
    condition = { for v in jsondecode(module.services[0].definitions["gateway"])[0].environment : v.name => v.value } == {
      ORDERS_URL   = "http://orders:3006"
      CORS_ORIGINS = "https://d111111abcdef8.cloudfront.net"
      CONSOLE      = "https://d111111abcdef8.cloudfront.net"
    }
    error_message = "A container of a larger application is told what its authors wrote, and nothing else."
  }
  assert {
    condition     = join(",", [for name, text in module.services[0].definitions : name if length(jsondecode(text)) > 1]) == "console,gateway"
    error_message = "Only what visitors reach gets an entrance."
  }
  assert {
    condition = alltrue([
      for line in ["proxy_set_header X-Forwarded-Proto https;", "proxy_pass http://127.0.0.1:${var.services["gateway"].port};", "\"~^ELB-HealthChecker\" d111111abcdef8.cloudfront.net;"] :
      strcontains(jsondecode(module.services[0].definitions["gateway"])[1].environment[0].value, line)
    ])
    error_message = "The entrance says that visitors come over HTTPS, and asks for the health under the public name."
  }
  assert {
    condition     = output.services["gateway"].load_balancers[0].containerName == "entrance" && length(output.services["orders"].load_balancers) == 0
    error_message = "The runner turns the load balancer to the entrance with the release that has one."
  }
  assert {
    condition = {
      for name, one in output.services : name => [one.reads_secrets, one.keeps_files] if name != "console"
      } == {
      gateway = [false, false]
      orders  = [true, true]
      queue   = [true, false]
    }
    error_message = "The runner knows whom it may leave alone and who must not run twice at a time."
  }
  assert {
    condition = alltrue([
      for name in ["DATABASE_URL", "QUEUE_URL"] : !contains(jsondecode(module.services[0].definitions["orders"])[0].environment[*].name, name) &&
      contains(jsondecode(module.services[0].definitions["orders"])[0].secrets[*].name, name)
    ])
    error_message = "A text with a password stands in no task definition; it comes from a secret."
  }
  assert {
    condition     = jsondecode(nonsensitive(aws_secretsmanager_secret_version.wiring[0].secret_string))["orders__QUEUE_URL"] == "amqp://app:${nonsensitive(random_password.shared["QUEUE_PASSWORD"].result)}@queue:5672"
    error_message = "Two containers share the random text."
  }
  assert {
    condition     = jsondecode(nonsensitive(aws_secretsmanager_secret_version.wiring[0].secret_string))["queue__DEFAULT_PASS"] == nonsensitive(random_password.shared["QUEUE_PASSWORD"].result)
    error_message = "The queue knows it too."
  }
  assert {
    condition     = { for v in jsondecode(module.services[0].definitions["orders"])[0].environment : v.name => v.value }["MEDIA"] == "https://d111111abcdef8.cloudfront.net/_files/files"
    error_message = "Visitors read public files at the application's own address."
  }
  assert {
    condition     = { for v in jsondecode(module.services[0].definitions["orders"])[0].environment : v.name => v.value }["MODE"] == "a {{gap}} that nobody knows"
    error_message = "What nothing is known about stays as it is."
  }
  assert {
    condition     = [for s in jsondecode(module.services[0].definitions["orders"])[0].secrets : s.valueFrom if s.name == "JWT_SECRET"] == ["arn:aws:secretsmanager:eu-west-1:111122223333:secret:cloudpilot/x/app-AbCdEf:JWT_SECRET::11111111-1111-1111-1111-111111111111"]
    error_message = "A secret of a person is pinned to its version."
  }
  assert {
    condition     = toset(keys(output.services)) == toset(["gateway", "console", "orders", "queue"]) && toset(keys(output.jobs)) == toset(["migrate"])
    error_message = "A job is a task that the runner starts, and no service."
  }
  assert {
    condition     = toset(keys(module.balancer[0].target_group_arns)) == toset(["gateway", "console"])
    error_message = "Only what visitors reach stands behind the load balancer."
  }
  assert {
    condition     = toset(keys(output.addresses)) == toset(["console"]) && output.task_public_ip == false
    error_message = "A second front has an address of its own; behind a NAT gateway no task has a public one."
  }
}

run "two_containers_cannot_have_one_name" {
  command = plan

  variables {
    services = {
      one = {
        image   = "111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/app@sha256:0000000000000000000000000000000000000000000000000000000000000000"
        wired   = true
        port    = 80
        path    = "/"
        seen_as = "api"
        ports   = { "80" = 80 }
      }
      two = {
        image   = "111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/app@sha256:0000000000000000000000000000000000000000000000000000000000000000"
        wired   = true
        port    = 80
        seen_as = "api"
        ports   = { "80" = 80 }
      }
    }
  }

  expect_failures = [var.services]
}

# ───────────── environments that share a network
run "one_that_lets_others_in" {
  command = plan

  variables {
    doors = 6
  }

  assert {
    condition     = length(output.for_guests.doors) == 6 && output.for_guests.doors["0"].port == 14100
    error_message = "Doors are numbered, so whoever got one keeps it."
  }
  assert {
    condition     = module.network[0].guests_security_group_id != null
    error_message = "The rules of guests stand apart: the list of CloudFront's addresses fills a group."
  }
}

run "one_that_lives_with_another" {
  command = plan

  variables {
    services = {
      web = {
        image = "111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/web@sha256:0000000000000000000000000000000000000000000000000000000000000000"
        port  = 3000
        path  = "/"
      }
      api = {
        image = "111122223333.dkr.ecr.eu-west-1.amazonaws.com/cloudpilot/api@sha256:0000000000000000000000000000000000000000000000000000000000000000"
        port  = 8000
        path  = "/api"
      }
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
    inside = {
      vpc_id             = "vpc-1"
      private_subnet_ids = ["subnet-1", "subnet-2"]
      task_subnet_ids    = ["subnet-3", "subnet-4"]
      task_public_ip     = true
      balancer           = { arn = "arn:aws:elasticloadbalancing:eu-west-1:111122223333:loadbalancer/net/other/0", dns_name = "other.elb.aws", security_group_id = "sg-guests" }
      doors              = { web = { port = 14100, vpc_origin_id = "vo_1" }, api = { port = 14103, vpc_origin_id = "vo_2" } }
    }
  }

  assert {
    condition     = module.network[0].vpc_id == "vpc-1" && module.network[0].edge_security_group_id == null && module.network[0].guests_security_group_id == null
    error_message = "It makes no network, no load balancer and nothing for guests."
  }
  assert {
    condition     = module.balancer[0].arn == var.inside.balancer.arn && local.listeners == { web = 14100, api = 14103 }
    error_message = "Each service listens where its door leads to."
  }
  assert {
    condition     = output.for_guests == null
    error_message = "A guest lets nobody else in."
  }
}

run "a_guest_with_a_way_out_of_its_own" {
  command = plan

  variables {
    one_way_out = true
    inside = {
      vpc_id             = "vpc-1"
      private_subnet_ids = []
      task_subnet_ids    = []
      task_public_ip     = true
      balancer           = { arn = "a", dns_name = "b", security_group_id = "c" }
      doors              = { app = { port = 14100, vpc_origin_id = "vo_1" } }
    }
  }

  expect_failures = [var.inside]
}
