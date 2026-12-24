variable "texts" {
  type        = map(string)
  description = "Texts with gaps such as {{DB_HOST}}."
}

variable "facts" {
  type        = map(string)
  description = "What the gaps stand for. The names are known before anything is created, the values often only afterwards."
}
