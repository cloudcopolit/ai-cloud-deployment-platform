output "url" {
  description = "Address of the application."
  value       = module.edge.url
}

output "health_url" {
  description = "Checked after every release; works before the customer's DNS record exists."
  value       = "https://${module.edge.cloudfront_domain}${coalesce(one([for service in values(var.services) : service.health_path if service.path == "/" && !service.own_address]), "/")}"
}

output "health_known" {
  description = "False when the address above is a guess: then any answer but an error of the server is good."
  value       = alltrue([for service in values(var.services) : service.health_known if service.path == "/" && !service.own_address])
}

output "cloudfront_domain" {
  description = "Target of the customer's DNS record."
  value       = module.edge.cloudfront_domain
}

output "distribution_id" {
  description = "CloudFront distribution."
  value       = module.edge.distribution_id
}

output "cluster_name" {
  description = "ECS cluster, or null for a site on its own."
  value       = one(module.services[*].cluster_name)
}

output "services" {
  description = "What the runner needs to roll out each service."
  value       = local.running ? module.services[0].services : {}
}

output "jobs" {
  description = "Tasks that run once before the services of a release start."
  value       = local.running ? module.services[0].jobs : {}
}

output "addresses" {
  description = "Addresses of the services that have one of their own, and where each is asked whether it works."
  value = {
    for name, address in module.address : name => {
      url          = address.url
      health_url   = "${address.url}${coalesce(var.services[name].health_path, "/")}"
      health_known = var.services[name].health_known
    }
  }
}

output "task_public_ip" {
  description = "Whether a one-off task needs a public address."
  value       = local.running ? module.network[0].task_public_ip : true
}

output "log_group" {
  description = "Log group of the services."
  value       = one(module.services[*].log_group)
}

output "subnet_ids" {
  description = "Subnets for one-off tasks such as migrations."
  value       = local.running ? module.network[0].task_subnet_ids : []
}

output "task_security_group_id" {
  description = "Security group for one-off tasks."
  value       = one(module.network[*].task_security_group_id)
}

output "database_identifier" {
  description = "RDS instance, or null."
  value       = one(module.database[*].identifier)
}

output "for_guests" {
  description = "What an environment has to know to live in this network, or null when none may."
  value = length(local.doors) == 0 ? null : {
    vpc_id             = module.network[0].vpc_id
    private_subnet_ids = module.network[0].private_subnet_ids
    task_subnet_ids    = module.network[0].task_subnet_ids
    task_public_ip     = module.network[0].task_public_ip
    balancer = {
      arn               = module.balancer[0].arn
      dns_name          = module.balancer[0].dns_name
      security_group_id = module.network[0].guests_security_group_id
    }
    doors = { for number, port in local.doors : number => { port = port, vpc_origin_id = aws_cloudfront_vpc_origin.door[number].id } }
  }
}
