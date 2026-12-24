# Fills the gaps in texts that come from a customer's repository or settings. They are data: a text is
# cut at "{{" and put together again, and nothing in it is ever read as code. A gap that nothing is
# known about stays as it is.
locals {
  filled = {
    for name, text in var.texts : name => join("", [
      for i, part in split("{{", text) : i == 0 ? part
      : strcontains(part, "}}") && contains(keys(var.facts), split("}}", part)[0])
      ? "${var.facts[split("}}", part)[0]]}${join("}}", slice(split("}}", part), 1, length(split("}}", part))))}"
      : "{{${part}"
    ])
  }
}
