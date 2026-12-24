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

variable "one_way_out" {
  type        = bool
  default     = false
  description = "The tasks have no public addresses and leave through one NAT gateway. For many tasks that costs less."
}

variable "speak_to_each_other" {
  type        = bool
  default     = false
  description = "The tasks call each other directly, by name, and not through the load balancer."
}

variable "folders" {
  type        = bool
  default     = false
  description = "The tasks use folders on a shared file system."
}
