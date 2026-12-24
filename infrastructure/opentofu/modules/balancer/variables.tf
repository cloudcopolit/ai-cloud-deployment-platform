variable "name_prefix" {
  type        = string
  description = "Prefix of every resource name."
}

variable "vpc_id" {
  type        = string
  description = "The environment's VPC."
}

variable "subnet_ids" {
  type        = list(string)
  description = "Private subnets of the load balancer."
}

variable "security_group_id" {
  type        = string
  description = "Security group of the load balancer."
}

variable "services" {
  type = map(object({
    port          = number
    listener_port = number
    health_path   = optional(string)
    health_known  = optional(bool, true)
  }))
  description = "Services that listen on a port, by name. Without a health path an open port is enough."
}
