# A network for one environment, or a place in the network of another one: then only the firewalls
# in security.tf are made here. Nothing in it accepts a connection from the internet: visitors reach
# CloudFront, which enters through its own interfaces inside the VPC (VPC origins).

data "aws_availability_zones" "available" {
  state = "available"
}

data "aws_region" "current" {}

locals {
  azs = slice(data.aws_availability_zones.available.names, 0, 2)
  own = var.inside == null
  # known before the network is made, so things can be counted from it
  zones  = local.own ? 2 : 0
  vpc_id = local.own ? one(aws_vpc.this[*].id) : var.inside.vpc_id
}

resource "aws_vpc" "this" {
  count                = local.own ? 1 : 0
  cidr_block           = "10.42.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = "${var.name_prefix}-vpc" }
}

resource "aws_internet_gateway" "this" {
  count  = local.own ? 1 : 0
  vpc_id = aws_vpc.this[0].id
  tags   = { Name = "${var.name_prefix}-igw" }
}

# Tasks live here only to reach the internet without a NAT gateway; their security group admits
# nothing but the load balancer.
resource "aws_subnet" "public" {
  count                   = local.zones
  vpc_id                  = aws_vpc.this[0].id
  cidr_block              = cidrsubnet(aws_vpc.this[0].cidr_block, 8, count.index)
  availability_zone       = local.azs[count.index]
  map_public_ip_on_launch = false
  tags                    = { Name = "${var.name_prefix}-public-${count.index}" }
}

# No route to the internet: the load balancer and the database.
resource "aws_subnet" "private" {
  count             = local.zones
  vpc_id            = aws_vpc.this[0].id
  cidr_block        = cidrsubnet(aws_vpc.this[0].cidr_block, 8, 10 + count.index)
  availability_zone = local.azs[count.index]
  tags              = { Name = "${var.name_prefix}-private-${count.index}" }
}

resource "aws_route_table" "public" {
  count  = local.own ? 1 : 0
  vpc_id = aws_vpc.this[0].id
  tags   = { Name = "${var.name_prefix}-public" }
}

resource "aws_route" "internet" {
  count                  = local.own ? 1 : 0
  route_table_id         = aws_route_table.public[0].id
  destination_cidr_block = "0.0.0.0/0"
  gateway_id             = aws_internet_gateway.this[0].id
}

resource "aws_route_table_association" "public" {
  count          = local.zones
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public[0].id
}

# ───────────── one way out for many tasks
resource "aws_eip" "nat" {
  count  = var.one_way_out ? 1 : 0
  domain = "vpc"
  tags   = { Name = "${var.name_prefix}-nat" }
}

resource "aws_nat_gateway" "this" {
  count         = var.one_way_out ? 1 : 0
  allocation_id = aws_eip.nat[0].id
  subnet_id     = aws_subnet.public[0].id
  tags          = { Name = "${var.name_prefix}-nat" }

  depends_on = [aws_route.internet]
}

resource "aws_subnet" "tasks" {
  count             = var.one_way_out ? 2 : 0
  vpc_id            = aws_vpc.this[0].id
  cidr_block        = cidrsubnet(aws_vpc.this[0].cidr_block, 8, 20 + count.index)
  availability_zone = local.azs[count.index]
  tags              = { Name = "${var.name_prefix}-tasks-${count.index}" }
}

resource "aws_route_table" "tasks" {
  count  = var.one_way_out ? 1 : 0
  vpc_id = aws_vpc.this[0].id
  tags   = { Name = "${var.name_prefix}-tasks" }
}

resource "aws_route" "through_nat" {
  count                  = var.one_way_out ? 1 : 0
  route_table_id         = aws_route_table.tasks[0].id
  destination_cidr_block = "0.0.0.0/0"
  nat_gateway_id         = aws_nat_gateway.this[0].id
}

resource "aws_route_table_association" "tasks" {
  count          = var.one_way_out ? 2 : 0
  subnet_id      = aws_subnet.tasks[count.index].id
  route_table_id = aws_route_table.tasks[0].id
}

# The layers of every image come from S3. This way is free, the one through the NAT gateway is not.
resource "aws_vpc_endpoint" "s3" {
  count             = var.one_way_out ? 1 : 0
  vpc_id            = aws_vpc.this[0].id
  service_name      = "com.amazonaws.${data.aws_region.current.name}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.tasks[0].id]
  tags              = { Name = "${var.name_prefix}-s3" }
}
