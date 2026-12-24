variable "name_prefix" {
  type        = string
  description = "Prefix of every resource name."
}

variable "environment_id" {
  type        = string
  description = "CloudPilot environment id."
}

variable "region" {
  type        = string
  description = "AWS region of the logs."
}

variable "services" {
  type = map(object({
    image       = string
    port        = number
    command     = list(string)
    cpu         = number
    memory      = number
    min_tasks   = number
    max_tasks   = number
    environment = map(string)
  }))
  description = "Services by name. Without a port a service is a background worker."
}

variable "subnet_ids" {
  type        = list(string)
  description = "Subnets of the tasks."
}

variable "security_group_id" {
  type        = string
  description = "Security group of the tasks."
}

variable "target_group_arns" {
  type        = map(string)
  default     = {}
  nullable    = false # null without a load balancer
  description = "Target group of each service that listens on a port."
}

variable "environment" {
  type        = map(string)
  description = "Plain variables every service gets, never secrets."
}

variable "database_secret" {
  # An object: that there is a database is known before the ARN is, and things are counted from it.
  type        = object({ arn = string })
  default     = null
  description = "Secret with DATABASE_URL and DB_PASSWORD, or null without a managed database."
}

variable "database_aliases" {
  type        = map(string)
  default     = {}
  description = "Other names under which the application reads DATABASE_URL or DB_PASSWORD."
}

variable "app_secret" {
  type = object({
    arn        = string
    version_id = string
    names      = list(string)
  })
  default     = null
  description = "The environment's own secret: one JSON object, one key per variable."
}

variable "log_retention_days" {
  type        = number
  description = "Days the application's logs are kept."
}

variable "permissions_boundary_arn" {
  type        = string
  description = "Boundary every created role carries (ADR-027)."
}
