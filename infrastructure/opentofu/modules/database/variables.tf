variable "name_prefix" {
  type        = string
  description = "Prefix of every resource name."
}

variable "environment_id" {
  type        = string
  description = "CloudPilot environment id."
}

variable "subnet_ids" {
  type        = list(string)
  description = "Private subnets of the database."
}

variable "security_group_id" {
  type        = string
  description = "Security group that admits only the tasks."
}

variable "engine" {
  type        = string
  description = "Database engine."
  validation {
    condition     = contains(["postgres", "mysql"], var.engine)
    error_message = "The engine must be postgres or mysql."
  }
}

variable "engine_version" {
  type        = string
  description = "Major version (postgres) or major.minor version (mysql)."
}

variable "instance_class" {
  type        = string
  description = "RDS instance class."
}

variable "storage_gb" {
  type        = number
  description = "Storage at creation."
}

variable "max_storage_gb" {
  type        = number
  description = "Storage may grow up to this size by itself."
}

variable "multi_az" {
  type        = bool
  description = "Keep a standby in a second Availability Zone."
}

variable "backup_days" {
  type        = number
  description = "Days of automatic backups; 0 turns them off."
}

variable "final_snapshot" {
  type        = bool
  description = "Keep a snapshot when the environment is destroyed."
}

variable "require_tls" {
  type        = bool
  description = "Refuse connections without TLS."
}

variable "deletion_protection" {
  type        = bool
  default     = false
  description = "Refuse to delete the database. Off for customers: CloudPilot protects the environment itself."
}
