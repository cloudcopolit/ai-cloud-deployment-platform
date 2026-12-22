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

variable "container_port" {
  type        = number
  description = "Port the application listens on."
}

variable "health_path" {
  type        = string
  description = "Path that answers 2xx or 3xx when the application is healthy."
}

variable "allowed_cidrs" {
  type        = list(string)
  default     = []
  description = "IPv4 ranges that may open the application; empty means everyone."
}

variable "domain" {
  type = object({
    name            = string
    certificate_arn = string
  })
  default     = null
  description = "Customer domain with an issued ACM certificate in us-east-1."
}
