variable "name_prefix" {
  type        = string
  description = "Prefix of every resource name."
}

variable "buckets" {
  type        = map(object({ public = bool }))
  description = "Buckets of the application, by their short name. Of a public one visitors read the files through CloudFront."
}

variable "allowed_origins" {
  type        = list(string)
  description = "Addresses whose pages may send files straight to a bucket."
}
