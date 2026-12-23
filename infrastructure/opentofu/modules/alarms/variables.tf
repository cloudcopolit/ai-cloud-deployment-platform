variable "name_prefix" {
  type        = string
  description = "Short prefix for AWS names (cp- plus 8 hex)."
}

variable "endpoint" {
  type        = string
  description = "Address of CloudPilot that takes the alarms."
  validation {
    condition     = startswith(var.endpoint, "https://")
    error_message = "Alarms are only sent to an address with https."
  }
}

variable "alarms" {
  type = map(object({
    namespace  = string
    metric     = string
    dimensions = map(string)
    threshold  = number
    below      = optional(bool, false) # too little is wrong, not too much
    period     = optional(number, 300)
    periods    = optional(number, 3)
    needed     = optional(number, 3) # of these periods
  }))
  default     = {}
  description = "What is watched, by kind and part, for example cpu-web. CloudPilot reads the names."
}

variable "error_rate" {
  type        = object({ distribution_id = string, percent = number })
  default     = null
  description = "Watch how many visitors get an error. CloudFront tells it in us-east-1 only."
}
