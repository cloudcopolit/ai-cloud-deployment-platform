variable "name_prefix" {
  type        = string
  description = "Prefix of every resource name."
}

variable "service_ports" {
  type        = list(number)
  description = "Ports the services listen on; empty when only workers run."
}

variable "listener_ports" {
  type        = object({ from = number, to = number })
  description = "Range in which the load balancer listens, one port per service."
}

variable "database_port" {
  type        = number
  default     = null
  description = "Port of the managed database, or null without one."
}

variable "cache_port" {
  type        = number
  default     = null
  description = "Port of the managed cache, or null without one."
}

variable "egress_ports" {
  type        = list(number)
  default     = []
  description = "Outbound TCP ports besides 443, for example 587 for mail."
}
