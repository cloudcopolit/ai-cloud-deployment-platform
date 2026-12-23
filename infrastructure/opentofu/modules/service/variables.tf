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

variable "image" {
  type        = string
  description = "Container image pinned by digest."
}

variable "container_port" {
  type        = number
  description = "Port the application listens on."
}

variable "cpu" {
  type        = number
  description = "Fargate CPU units per task."
}

variable "memory" {
  type        = number
  description = "Memory per task in MiB."
}

variable "min_tasks" {
  type        = number
  description = "Tasks that always run."
}

variable "max_tasks" {
  type        = number
  description = "Most tasks under load."
}

variable "subnet_ids" {
  type        = list(string)
  description = "Subnets of the tasks."
}

variable "security_group_id" {
  type        = string
  description = "Security group of the tasks."
}

variable "target_group_arn" {
  type        = string
  description = "Target group the tasks register in."
}

variable "environment" {
  type        = map(string)
  description = "Plain environment variables, never secrets."
}

variable "database_secret_arn" {
  type        = string
  default     = null
  description = "Secret with DATABASE_URL and DB_PASSWORD, or null without a managed database."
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
