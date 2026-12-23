variable "name_prefix" {
  type        = string
  description = "Prefix of every resource name."
}

variable "subnet_ids" {
  type        = list(string)
  description = "Private subnets of the cache."
}

variable "security_group_id" {
  type        = string
  description = "Security group that admits only the tasks."
}

variable "node_type" {
  type        = string
  description = "ElastiCache node type."
}

variable "standby" {
  type        = bool
  description = "Keep a copy in a second Availability Zone."
}
