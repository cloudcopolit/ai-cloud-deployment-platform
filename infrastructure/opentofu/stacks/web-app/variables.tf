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
variable "image" {
  type        = string
  description = "Container image pinned by digest (ADR-025)."
  validation {
    condition     = can(regex("@sha256:[0-9a-f]{64}$", var.image))
    error_message = "The image must be pinned by digest (ending in @sha256: and 64 hex)."
  }
}

variable "container_port" {
  type        = number
  description = "Port the application listens on."
}

variable "health_path" {
  type        = string
  description = "Path that answers 2xx or 3xx when the application is healthy."
  validation {
    condition     = startswith(var.health_path, "/")
    error_message = "The health_path must start with a slash."
  }
}

variable "environment" {
  type        = map(string)
  default     = {}
  description = "Plain environment variables (never secrets)."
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

# ───────────── size
variable "cpu" {
  type        = number
  default     = 256
  description = "Fargate CPU units per task."
}

variable "memory" {
  type        = number
  default     = 512
  description = "Memory per task in MiB."
}

variable "min_tasks" {
  type        = number
  default     = 1
  description = "Tasks that always run."
  validation {
    condition     = var.min_tasks >= 1
    error_message = "At least one task must run."
  }
}

variable "max_tasks" {
  type        = number
  default     = 1
  description = "Most tasks under load; the same as min_tasks for a fixed size."
  validation {
    condition     = var.max_tasks >= var.min_tasks
    error_message = "The max_tasks must not be smaller than min_tasks."
  }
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
}

variable "log_retention_days" {
  type        = number
  default     = 7
  description = "Days the application's logs are kept."
}
