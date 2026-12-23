variable "stage" {
  type        = string
  default     = "production"
  description = "Which copy of the platform this is; part of every name."

  validation {
    condition     = can(regex("^[a-z]{3,10}$", var.stage))
    error_message = "The stage has 3 to 10 small letters."
  }
}

variable "region" {
  type        = string
  description = "AWS region of everything but the firewall."
}

variable "images" {
  type = object({
    api      = string
    runner   = string
    frontend = string
    ops      = string
    proxy    = string
  })
  description = "Images of this release. A tag can move, so each is named by its digest."

  validation {
    condition     = alltrue([for image in values(var.images) : can(regex("@sha256:[0-9a-f]{64}$", image))])
    error_message = "Name every image by its digest (…@sha256:…)."
  }
}

variable "domain" {
  type        = object({ name = string, certificate_arn = string })
  default     = null
  description = "Public address, with an issued certificate in us-east-1. Without it: a cloudfront.net address."
}

variable "ops_domain" {
  type        = object({ name = string, certificate_arn = string })
  default     = null
  description = "Address of the operations console."
}

variable "staff_addresses" {
  type        = list(string)
  description = "IPv4 ranges the operations console answers to. Staff sign in as well."

  validation {
    condition = length(var.staff_addresses) > 0 && alltrue([
      for range in var.staff_addresses : can(cidrhost(range, 0)) && try(tonumber(split("/", range)[1]) >= 16, false)
    ])
    error_message = "List at least one IPv4 range, none larger than /16."
  }
}

variable "staff_github_org" {
  type        = string
  description = "GitHub organization whose members may be staff."
}

variable "alarm_email" {
  type        = string
  description = "Who is told when something is wrong, and when the month becomes expensive."
}

variable "monthly_budget_usd" {
  type        = number
  description = "What a month may cost before somebody is told."
}

variable "settings" {
  type        = map(string)
  default     = {}
  description = "Further settings of the API, the workers and the runners (backend/app/core/config.py). Never a secret."

  validation {
    condition     = alltrue([for name in keys(var.settings) : !can(regex("(SECRET|PASSWORD|_KEY$|TOKEN|DATABASE_URL)", name)) || name == "PROGRAMS_PUBLIC_KEY"])
    error_message = "Secrets belong into the secret of the applications, not here."
  }
}

variable "optional_secrets" {
  type        = map(list(string))
  default     = {}
  description = "Further names from the secret of the applications for a service, for example { worker = [\"GROQ_API_KEY\"] }."
}

variable "database" {
  type = object({
    instance_class = optional(string, "db.t4g.small")
    connections    = optional(number, 200) # what PostgreSQL allows on this class
    storage_gb     = optional(number, 20)
    max_storage_gb = optional(number, 200)
    multi_az       = optional(bool, true)
    backup_days    = optional(number, 14)
  })
  default     = {}
  description = "Size and safety of the database."
}

variable "sizes" {
  type = map(object({
    cpu       = optional(number)
    memory    = optional(number)
    min_tasks = optional(number)
    max_tasks = optional(number)
  }))
  default     = {}
  description = "Differences from the sizes in services.tf, by service."
}

variable "permissions_boundary_arn" {
  type        = string
  description = "Limit of every role made here (output of ./bootstrap). The workflow may not make a role without it."
}

variable "app_secret_arn" {
  type        = string
  description = "Secret with the keys of other services (output of ./bootstrap). A person fills it; the values never pass through here."
}

variable "server_keys" {
  type        = list(string)
  default     = []
  description = "ARNs of the keys that sign orders for customers' servers, the newest first (output of ./bootstrap). Without one, servers cannot be connected."
}

variable "seals_bucket" {
  type        = string
  default     = null
  description = "Bucket for the daily seals of the activity logs (output of ./bootstrap). Without it nothing is sealed."
}
