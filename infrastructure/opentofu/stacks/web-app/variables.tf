variable "environment_id" {
  type        = string
  description = "CloudPilot environment id; tags every resource and names the state."
}

variable "name_prefix" {
  type        = string
  description = "Short prefix for AWS names (cp- plus 8 hex)."
  validation {
    condition     = can(regex("^cp-[0-9a-f]{8}$", var.name_prefix))
    error_message = "The name_prefix must look like cp-1a2b3c4d."
  }
}

variable "region" {
  type        = string
  description = "AWS region of the environment."
}

variable "tags" {
  type        = map(string)
  default     = {}
  description = "Extra tags for every resource."
}

variable "permissions_boundary_arn" {
  type        = string
  default     = null
  description = "Boundary for every role this stack creates. CloudPilot always sets it (ADR-027)."
}

# ───────────── application
variable "services" {
  type = map(object({
    image        = string
    port         = optional(number)      # none: a background worker
    path         = optional(string)      # "/", "/api" …; none: only the other services reach it
    strip_path   = optional(bool, false) # the service does not know the path it is published under
    health_path  = optional(string, "/")
    health_known = optional(bool, true) # false: "/" is a guess, so 404 there is an answer as well
    command      = optional(list(string))
    cpu          = optional(number, 256)
    memory       = optional(number, 512)
    min_tasks    = optional(number, 1)
    max_tasks    = optional(number, 1)
    environment  = optional(map(string), {})
    # Of an application of many containers. "wired": its environment is complete, with gaps such as
    # {{DB_HOST}}; nothing that others get is added.
    wired          = optional(bool, false)
    job            = optional(bool, false)     # runs once at each release
    own_address    = optional(bool, false)     # answers visitors at an address of its own
    seen_as        = optional(string)          # its name for the other containers
    ports          = optional(map(number), {}) # port as the others know it: port of the container
    entrypoint     = optional(list(string))
    health_command = optional(list(string))
    secrets        = optional(map(string), {}) # variable: name in the environment's own secret
    folders        = optional(map(string), {}) # name of a shared folder: path in the container
  }))
  default     = {}
  description = "Containers of the environment, by name."

  validation {
    condition     = alltrue([for name in keys(var.services) : can(regex("^[a-z][a-z0-9-]{0,18}[a-z0-9]$", name)) && name != "site"])
    error_message = "Service names are 2 to 20 lower-case letters, digits and dashes, and never \"site\"."
  }
  validation {
    condition     = alltrue([for service in values(var.services) : can(regex("@sha256:[0-9a-f]{64}$", service.image))])
    error_message = "Every image must be pinned by digest (ending in @sha256: and 64 hex)."
  }
  validation {
    condition = alltrue([for service in values(var.services) :
      startswith(service.health_path, "/") && can(regex("^/([a-z0-9_-]+(/[a-z0-9_-]+)*)?$", coalesce(service.path, "/")))
    ])
    error_message = "Paths start with a slash and have no slash at the end."
  }
  validation {
    condition     = length(distinct([for service in values(var.services) : service.path if service.path != null && !service.own_address])) == length([for service in values(var.services) : service if service.path != null && !service.own_address])
    error_message = "Two services have the same path."
  }
  validation {
    condition     = alltrue([for service in values(var.services) : service.port != null || service.path == null])
    error_message = "A service without a port cannot have a path."
  }
  validation {
    condition     = alltrue([for service in values(var.services) : service.min_tasks >= 1 && service.max_tasks >= service.min_tasks])
    error_message = "At least one task must run, and max_tasks must not be smaller than min_tasks."
  }
  validation {
    condition     = alltrue([for service in values(var.services) : !service.own_address || service.path == "/"])
    error_message = "A service with an address of its own answers \"/\" there."
  }
  validation {
    condition     = length(distinct(flatten([for service in values(var.services) : [for port in keys(service.ports) : "${service.seen_as}:${port}"] if service.seen_as != null]))) == length(flatten([for service in values(var.services) : keys(service.ports) if service.seen_as != null]))
    error_message = "Two containers have the same name and port."
  }
}

variable "site" {
  type = object({
    bucket  = string # shared by the static sites of the account; every release has its own folder
    release = string
    spa     = bool # one page whose own code decides what each address shows
  })
  default     = null
  description = "Static files that answer every path no service claims."

  validation {
    condition     = length([for service in values(var.services) : service if service.path == "/" && !service.own_address]) + (var.site == null ? 0 : 1) == 1
    error_message = "Exactly one service, or the site, must answer \"/\"."
  }
}

variable "environment" {
  type        = map(string)
  default     = {}
  description = "Plain variables every service gets (never secrets)."
}

variable "app_secret" {
  type = object({
    arn        = string
    version_id = string
    names      = list(string)
  })
  default     = null
  description = "The environment's secret variables, pinned to one version."
}

# ───────────── access
variable "allowed_cidrs" {
  type        = list(string)
  default     = []
  description = "IPv4 ranges that may open the application; empty means everyone."
  validation {
    condition     = alltrue([for c in var.allowed_cidrs : can(cidrnetmask(c)) && !endswith(c, "/0")])
    error_message = "The allowed_cidrs must be IPv4 ranges; leave the list empty for a public application."
  }
}

variable "domain" {
  type = object({
    name            = string
    certificate_arn = string
  })
  default     = null
  description = "Customer domain with an issued ACM certificate in us-east-1."
}

variable "egress_ports" {
  type        = list(number)
  default     = []
  description = "Outbound TCP ports besides 443, for example 587 for mail."
}

# ───────────── data and logs
variable "database" {
  type = object({
    engine         = string
    engine_version = string
    instance_class = string
    storage_gb     = number
    max_storage_gb = number
    multi_az       = bool
    backup_days    = number
    final_snapshot = bool
    require_tls    = bool
  })
  default     = null
  description = "Managed database, or null when the application needs none."
  validation {
    condition     = var.database == null || contains(["postgres", "mysql"], try(var.database.engine, ""))
    error_message = "The database engine must be postgres or mysql."
  }
  validation {
    condition     = var.database == null || length(var.services) > 0
    error_message = "A database needs a service that uses it."
  }
}

variable "cache" {
  type        = object({ node_type = string, standby = bool })
  default     = null
  description = "Managed cache that speaks the Redis protocol, or null."

  validation {
    condition     = var.cache == null || length(var.services) > 0
    error_message = "A cache needs a service that uses it."
  }
}

variable "log_retention_days" {
  type        = number
  default     = 7
  description = "Days the application's logs are kept."
}

variable "alarms" {
  type = object({
    endpoint       = string
    cpu_percent    = number
    memory_percent = number
    errors_percent = number
  })
  default     = null
  description = "What to raise an alarm about, or null when the customer did not ask for alarms."
}

# ───────────── an application of many containers
variable "random_secrets" {
  type        = list(string)
  default     = []
  description = "Secrets that only the containers share. Each becomes a random text for {{RANDOM_<name>}}."
}

variable "buckets" {
  type        = map(object({ public = bool }))
  default     = {}
  description = "Buckets for files that the application writes: {{BUCKET_<NAME>}} and {{BUCKET_<NAME>_URL}}."
  validation {
    condition     = alltrue([for name in keys(var.buckets) : can(regex("^[a-z][a-z0-9-]{0,19}$", name))])
    error_message = "Bucket names are up to 20 lower-case letters, digits and dashes."
  }
}

variable "one_way_out" {
  type        = bool
  default     = false
  description = "One NAT gateway in place of a public address for each task."
}

variable "keep_folders" {
  type        = bool
  default     = false
  description = "Daily backups of the shared folders."
}

# ───────────── environments that share a network (ADR-092)
variable "doors" {
  type        = number
  default     = 0
  description = "Ways in from CloudFront made in advance for environments that may live in this network."
  validation {
    condition     = var.doors >= 0 && var.doors <= 20
    error_message = "An AWS account may have 25 VPC origins: up to 20 of them for others."
  }
}

variable "inside" {
  type = object({
    vpc_id             = string
    private_subnet_ids = list(string)
    task_subnet_ids    = list(string)
    task_public_ip     = bool
    balancer           = object({ arn = string, dns_name = string, security_group_id = string })
    doors              = map(object({ port = number, vpc_origin_id = string })) # one for each service that listens
  })
  default     = null
  description = "Network and load balancer of another environment to live in, or null for its own."
  validation {
    condition     = var.inside == null || (!var.one_way_out && var.doors == 0)
    error_message = "An environment in the network of another one has no way out and no doors of its own."
  }
}
