variable "name_prefix" {
  type        = string
  description = "Prefix of every resource name."
}

variable "container_port" {
  type        = number
  description = "Port the application listens on."
}

variable "database_port" {
  type        = number
  default     = null
  description = "Port of the managed database, or null without one."
}

variable "egress_ports" {
  type        = list(number)
  default     = []
  description = "Outbound TCP ports besides 443, for example 587 for mail."
}
