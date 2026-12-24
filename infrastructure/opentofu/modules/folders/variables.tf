variable "name_prefix" {
  type        = string
  description = "Prefix of every resource name."
}

variable "folders" {
  type        = list(string)
  description = "Names of the folders."
}

variable "subnet_ids" {
  type        = list(string)
  description = "Private subnets, one in each Availability Zone of the containers."
}

variable "security_group_id" {
  type        = string
  description = "Security group that admits only the containers."
}

variable "backups" {
  type        = bool
  description = "Keep daily backups of the folders."
}
