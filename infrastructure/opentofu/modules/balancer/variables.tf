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

variable "security_group_ids" {
  type        = list(string)
  default     = []
  description = "Security groups of the load balancer."
}

variable "shared" {
  type        = object({ arn = string, dns_name = string })
  default     = null
  description = "Load balancer of another environment to use, or null for one of its own."
}

variable "services" {
  type = map(object({
    port          = number
    listener_port = number
    health_path   = optional(string)
    health_known  = optional(bool, true)
    public        = optional(bool, false)
  }))
  description = "Services that listen on a port, by name. Without a health path any answer of the application is enough."
}
