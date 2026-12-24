variable "name_prefix" {
  type        = string
  description = "Prefix of every resource name."
}

variable "environment_id" {
  type        = string
  description = "CloudPilot environment id."
}

variable "region" {
  type        = string
  description = "AWS region of the logs."
}

variable "services" {
  type = map(object({
    image       = string
    port        = optional(number)
    command     = optional(list(string))
    cpu         = number
    memory      = number
    min_tasks   = number
    max_tasks   = number
    environment = optional(map(string), {})
    # of an application of many containers
    wired          = optional(bool, false)         # it gets its own environment and nothing else
    balanced       = optional(bool, true)          # visitors or other services reach its port through the load balancer
    public         = optional(bool, false)         # visitors reach it, so its container gets an entrance
    host           = optional(string, "localhost") # the name under which they do
    job            = optional(bool, false)         # runs once at a release: a task, and no service
    seen_as        = optional(string)              # its name for the other containers
    ports          = optional(map(number), {})     # port as the others know it: port of the container
    entrypoint     = optional(list(string))
    health_command = optional(list(string))
    secrets        = optional(map(string), {})  # variable: where its value comes from
    folders        = optional(map(string), {})  # name of a shared folder: path in the container
    buckets        = optional(list(string), []) # ARNs of the buckets it uses
  }))
  description = "Services by name. Without a port a service is a background worker."
}

variable "entrance_image" {
  type        = string
  default     = "public.ecr.aws/docker/library/nginx:1.28-alpine"
  description = "nginx, the small proxy in front of each public container."
}

variable "entrance_port" {
  type        = number
  default     = 41080
  description = "Port of that proxy. The network has to let the load balancer through to it."
}

variable "subnet_ids" {
  type        = list(string)
  description = "Subnets of the tasks."
}

variable "security_group_id" {
  type        = string
  description = "Security group of the tasks."
}

variable "target_group_arns" {
  type        = map(string)
  default     = {}
  nullable    = false # null without a load balancer
  description = "Target group of each service that listens on a port."
}

variable "environment" {
  type        = map(string)
  default     = {}
  description = "Plain variables every service gets, never secrets."
}

variable "database_secret" {
  # An object: that there is a database is known before the ARN is, and things are counted from it.
  type        = object({ arn = string })
  default     = null
  description = "Secret with DATABASE_URL and DB_PASSWORD, or null without a managed database."
}

variable "database_aliases" {
  type        = map(string)
  default     = {}
  description = "Other names under which the application reads DATABASE_URL or DB_PASSWORD."
}

variable "app_secret" {
  type = object({
    arn        = string
    version_id = string
    names      = list(string)
  })
  default     = null
  description = "The environment's own secret: one JSON object, one key per variable."
}

variable "public_ip" {
  type        = bool
  default     = true
  description = "Give each task a public address, for a network without a NAT gateway."
}

variable "names" {
  type        = bool
  default     = false
  description = "The containers find each other by name (ECS Service Connect)."
}

variable "file_system" {
  type        = object({ id = string, access_points = map(string) })
  default     = null
  description = "File system with the shared folders, or null."
}

variable "wiring_secret_arn" {
  type        = string
  default     = null
  description = "Secret with the texts that the deployment itself puts together, such as addresses with a password."
}

variable "more_secrets" {
  type        = bool
  default     = false
  description = "Whether there is such a secret; known before its ARN is."
}

variable "log_retention_days" {
  type        = number
  description = "Days the application's logs are kept."
}

variable "permissions_boundary_arn" {
  type        = string
  description = "Boundary every created role carries (ADR-027)."
}
