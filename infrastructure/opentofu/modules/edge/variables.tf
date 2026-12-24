variable "name_prefix" {
  type        = string
  description = "Prefix of every resource name."
}

variable "load_balancer" {
  type        = object({ arn = string, dns_name = string })
  default     = null
  description = "Internal load balancer in front of the services; null for a site on its own."
}

variable "services" {
  type = map(object({
    listener_port = number
    path          = string
    strip_path    = bool
  }))
  description = "Services visitors can reach, and the path each one answers."
}

variable "site" {
  type        = object({ bucket_domain = string, release = string, spa = bool })
  default     = null
  description = "Folder with the static files that answer everything else."
}

variable "buckets" {
  type        = map(string)
  default     = {}
  description = "Public buckets of the application: name and domain. Their files are below /_files/<name>/."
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

variable "web_acl_arn" {
  type        = string
  default     = null
  description = "Web application firewall in us-east-1."
}

variable "doors" {
  type        = map(string)
  default     = {}
  description = "VPC origins that are there already, by service."
}
