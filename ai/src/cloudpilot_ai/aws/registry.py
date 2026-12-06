"""AWS Service Capability Registry (Phase 4): extensible registry of AWS services & checks."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class AWSServiceCapability:
    service_name: str
    tier: int  # 1 = deep cross-resource verification, 2 = structural/security/reliability checks
    terraform_types: tuple[str, ...] = ()
    cfn_types: tuple[str, ...] = ()
    rule_categories: tuple[str, ...] = ()
    notes: str = ""


class AWSServiceCapabilityRegistry:
    """Central registry mapping IaC resource types to supported AWS service capabilities."""

    def __init__(self) -> None:
        self._services: dict[str, AWSServiceCapability] = {}
        self._by_iac_type: dict[str, AWSServiceCapability] = {}

    def register(self, cap: AWSServiceCapability) -> None:
        self._services[cap.service_name] = cap
        for t in (*cap.terraform_types, *cap.cfn_types):
            self._by_iac_type[t] = cap

    def lookup_iac_type(self, resource_type: str) -> AWSServiceCapability | None:
        return self._by_iac_type.get(resource_type)

    def all_capabilities(self) -> list[AWSServiceCapability]:
        return list(self._services.values())


def default_aws_registry() -> AWSServiceCapabilityRegistry:
    reg = AWSServiceCapabilityRegistry()
    entries = [
        AWSServiceCapability(
            "VPC",
            1,
            ("aws_vpc",),
            ("AWS::EC2::VPC",),
            ("architecture", "networking"),
        ),
        AWSServiceCapability(
            "Subnets",
            1,
            ("aws_subnet",),
            ("AWS::EC2::Subnet",),
            ("architecture", "networking"),
        ),
        AWSServiceCapability(
            "Route Tables & IGW",
            1,
            ("aws_route_table", "aws_route", "aws_route_table_association", "aws_internet_gateway"),
            ("AWS::EC2::RouteTable", "AWS::EC2::Route", "AWS::EC2::InternetGateway"),
            ("networking",),
        ),
        AWSServiceCapability(
            "NAT Gateway",
            1,
            ("aws_nat_gateway",),
            ("AWS::EC2::NatGateway",),
            ("networking", "cost", "reliability"),
        ),
        AWSServiceCapability(
            "Security Groups & NACLs",
            1,
            ("aws_security_group", "aws_security_group_rule", "aws_network_acl"),
            ("AWS::EC2::SecurityGroup", "AWS::EC2::NetworkAcl"),
            ("networking", "iam_security"),
        ),
        AWSServiceCapability(
            "Elastic Load Balancing (ALB/NLB)",
            1,
            ("aws_lb", "aws_alb", "aws_lb_listener", "aws_lb_target_group"),
            (
                "AWS::ElasticLoadBalancingV2::LoadBalancer",
                "AWS::ElasticLoadBalancingV2::TargetGroup",
            ),
            ("architecture", "networking", "iam_security", "reliability"),
        ),
        AWSServiceCapability(
            "ECS (Fargate/EC2)",
            1,
            ("aws_ecs_cluster", "aws_ecs_service", "aws_ecs_task_definition"),
            ("AWS::ECS::Cluster", "AWS::ECS::Service", "AWS::ECS::TaskDefinition"),
            ("architecture", "networking", "iam_security", "reliability", "compatibility"),
        ),
        AWSServiceCapability(
            "ECR",
            1,
            ("aws_ecr_repository",),
            ("AWS::ECR::Repository",),
            ("iam_security", "networking"),
        ),
        AWSServiceCapability(
            "RDS",
            1,
            ("aws_db_instance", "aws_rds_cluster", "aws_db_subnet_group"),
            ("AWS::RDS::DBInstance", "AWS::RDS::DBSubnetGroup"),
            ("architecture", "networking", "iam_security", "reliability", "cost"),
        ),
        AWSServiceCapability(
            "S3",
            1,
            (
                "aws_s3_bucket",
                "aws_s3_bucket_public_access_block",
                "aws_s3_bucket_server_side_encryption_configuration",
            ),
            ("AWS::S3::Bucket",),
            ("iam_security", "cost"),
        ),
        AWSServiceCapability(
            "IAM",
            1,
            ("aws_iam_role", "aws_iam_policy", "aws_iam_role_policy"),
            ("AWS::IAM::Role", "AWS::IAM::Policy", "AWS::IAM::ManagedPolicy"),
            ("iam_security",),
        ),
        AWSServiceCapability(
            "KMS",
            1,
            ("aws_kms_key",),
            ("AWS::KMS::Key",),
            ("iam_security",),
        ),
        AWSServiceCapability(
            "Secrets Manager & SSM",
            1,
            ("aws_secretsmanager_secret", "aws_ssm_parameter"),
            ("AWS::SecretsManager::Secret", "AWS::SSM::Parameter"),
            ("iam_security",),
        ),
        AWSServiceCapability(
            "Lambda",
            1,
            ("aws_lambda_function", "aws_lambda_event_source_mapping"),
            ("AWS::Lambda::Function", "AWS::Serverless::Function"),
            ("architecture", "iam_security", "compatibility", "reliability"),
        ),
        AWSServiceCapability(
            "API Gateway",
            1,
            ("aws_api_gateway_rest_api", "aws_apigatewayv2_api"),
            ("AWS::ApiGateway::RestApi", "AWS::ApiGatewayV2::Api"),
            ("networking", "iam_security"),
        ),
        AWSServiceCapability(
            "CloudWatch",
            1,
            ("aws_cloudwatch_log_group",),
            ("AWS::Logs::LogGroup",),
            ("reliability", "cost"),
        ),
        AWSServiceCapability(
            "EC2 & EBS",
            2,
            ("aws_instance", "aws_ebs_volume", "aws_eip"),
            ("AWS::EC2::Instance", "AWS::EC2::Volume"),
            ("iam_security", "cost"),
        ),
        AWSServiceCapability(
            "EKS",
            2,
            ("aws_eks_cluster", "aws_eks_node_group"),
            ("AWS::EKS::Cluster",),
            ("networking", "iam_security"),
        ),
        AWSServiceCapability(
            "DynamoDB",
            2,
            ("aws_dynamodb_table",),
            ("AWS::DynamoDB::Table",),
            ("iam_security", "cost"),
        ),
        AWSServiceCapability(
            "ElastiCache",
            2,
            ("aws_elasticache_cluster", "aws_elasticache_replication_group"),
            ("AWS::ElastiCache::CacheCluster",),
            ("iam_security", "networking"),
        ),
        AWSServiceCapability(
            "SQS & SNS",
            2,
            ("aws_sqs_queue", "aws_sns_topic"),
            ("AWS::SQS::Queue", "AWS::SNS::Topic"),
            ("iam_security", "reliability"),
        ),
        AWSServiceCapability(
            "CloudFront & Route 53",
            2,
            ("aws_cloudfront_distribution", "aws_route53_record"),
            ("AWS::CloudFront::Distribution", "AWS::Route53::RecordSet"),
            ("networking", "iam_security"),
        ),
        AWSServiceCapability(
            "EventBridge, Step Functions, AutoScaling, CloudTrail, Config, Backup",
            2,
            (
                "aws_cloudwatch_event_rule",
                "aws_sfn_state_machine",
                "aws_autoscaling_group",
                "aws_cloudtrail",
                "aws_config_configuration_recorder",
                "aws_backup_plan",
            ),
            (
                "AWS::Events::Rule",
                "AWS::StepFunctions::StateMachine",
                "AWS::AutoScaling::AutoScalingGroup",
                "AWS::CloudTrail::Trail",
            ),
            ("reliability", "iam_security"),
        ),
    ]
    for cap in entries:
        reg.register(cap)
    return reg


@dataclass
class RegistrySummary:
    total_services: int = 0
    total_resource_types: int = 0
    services: list[str] = field(default_factory=list)
