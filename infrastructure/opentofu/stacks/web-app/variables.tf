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
    condition     = length(distinct([for service in values(var.services) : service.path if service.path != null])) == length([for service in values(var.services) : service if service.path != null])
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
    condition     = length([for service in values(var.services) : service if service.path == "/"]) + (var.site == null ? 0 : 1) == 1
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
