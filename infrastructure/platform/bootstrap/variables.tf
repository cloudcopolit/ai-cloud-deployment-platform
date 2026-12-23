variable "region" {
  type        = string
  description = "AWS region of the platform."
}

variable "repository" {
  type        = string
  default     = "cloudcopolit/ai-cloud-deployment-platform"
  description = "The only GitHub repository whose workflows get in."
}

variable "plan_environment" {
  type        = string
  default     = "platform-plan"
  description = "GitHub environment that builds images and plans. Limit it to the branch dev."
}

variable "apply_environment" {
  type        = string
  default     = "platform-production"
  description = "GitHub environment that applies an approved plan. Give it required reviewers."
}

variable "seal_days" {
  type        = number
  default     = 400
  description = "How long a daily seal of the activity logs cannot be changed or deleted."
}

variable "seal_mode" {
  type        = string
  default     = "COMPLIANCE"
  description = "COMPLIANCE: nobody can lift it before its time, not even the account's owner. GOVERNANCE: whoever has a special right can; for a stage that is thrown away."

  validation {
    condition     = contains(["COMPLIANCE", "GOVERNANCE"], var.seal_mode)
    error_message = "Choose COMPLIANCE or GOVERNANCE."
  }
}
