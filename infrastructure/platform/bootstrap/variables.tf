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
