"""Phase 4: CloudFormation / AWS SAM YAML generator, structural validator, and deploy CLI helper.

Supports two network modes for container archetypes:
- ``network_mode="managed"`` (default): Emits a complete 2-AZ VPC with 2 public + 2 private
  subnets, Internet Gateway, route tables & associations, optional NAT Gateway, least-privilege
  ALB/Service/DB Security Groups, ALB TargetGroup + Listener, and ECS Service attachment.
- ``network_mode="external"``: Skips VPC/subnet/IGW emission and parameterizes ``ExistingVpcId``
  and ``ExistingSubnetIds`` so users can deploy into an existing VPC.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import Field

from cloudpilot_ai.contracts import ArchitecturePlan, Component, ComponentType, Strict
from cloudpilot_ai.deployment.deployment_binding import EcsBinding, ecs_bindings, health_path

NetworkMode = Literal["managed", "external"]


class TemplateValidationIssue(Strict):
    severity: Literal["ERROR", "WARNING"]
    code: str
    resource_id: str | None = None
    message: str


class TemplateValidationResult(Strict):
    valid: bool
    format: Literal["cloudformation", "sam", "terraform", "ansible"]
    validator: Literal["cfn-lint", "builtin"] = "builtin"
    issues: list[TemplateValidationIssue] = Field(default_factory=list)
    cfn_lint_ran: bool = False


class DeploymentArtifact(Strict):
    format: Literal["cloudformation", "sam", "terraform", "ansible"]
    stack_name: str
    region: str
    network_mode: NetworkMode = "managed"
    template_yaml: str
    validation: TemplateValidationResult
    deploy_commands: list[str]


def _pascal_id(component_id: str) -> str:
    parts = [p for p in re.split(r"[^a-zA-Z0-9]+", component_id) if p]
    raw = "".join(p[:1].upper() + p[1:] for p in parts) or "Resource"
    return raw if raw[0].isalpha() else f"Res{raw}"


class _CFNTag:
    def __init__(self, tag: str, value: Any) -> None:
        self.tag = tag
        self.value = value


def _cfn_representer(tag_name: str):
    def _rep(dumper: yaml.SafeDumper, data: _CFNTag) -> yaml.Node:
        if isinstance(data.value, list):
            return dumper.represent_sequence(tag_name, data.value)
        return dumper.represent_scalar(tag_name, str(data.value))

    return _rep


class _CFNDumper(yaml.SafeDumper):
    pass


_CFNDumper.add_representer(_CFNTag, lambda d, data: _cfn_representer(data.tag)(d, data))


class _CFNLoader(yaml.SafeLoader):
    pass


def _construct_cfn_tag(loader: yaml.SafeLoader, tag_suffix: str, node: yaml.Node) -> dict[str, Any]:
    if isinstance(node, yaml.ScalarNode):
        return {f"Fn::{tag_suffix}": loader.construct_scalar(node)}
    if isinstance(node, yaml.SequenceNode):
        return {f"Fn::{tag_suffix}": loader.construct_sequence(node)}
    if isinstance(node, yaml.MappingNode):
        return {f"Fn::{tag_suffix}": loader.construct_mapping(node)}
    return {f"Fn::{tag_suffix}": str(node)}


_CFNLoader.add_multi_constructor("!", _construct_cfn_tag)


def _emit_managed_network(
    resources: dict[str, dict[str, Any]],
    vpc_comp: Component,
    region: str,
) -> tuple[Any, list[Any], list[Any]]:
    """Emit 2-AZ VPC, IGW, 2 public + 2 private subnets, route tables, and optional NAT."""
    cidr = str(vpc_comp.config.get("cidr") or "10.42.0.0/16")
    resources["Vpc"] = {
        "Type": "AWS::EC2::VPC",
        "Properties": {
            "CidrBlock": cidr,
            "EnableDnsHostnames": True,
            "EnableDnsSupport": True,
            "Tags": [{"Key": "Name", "Value": f"{vpc_comp.id}-vpc"}],
        },
    }
    resources["InternetGateway"] = {
        "Type": "AWS::EC2::InternetGateway",
        "Properties": {"Tags": [{"Key": "Name", "Value": f"{vpc_comp.id}-igw"}]},
    }
    resources["VpcGatewayAttachment"] = {
        "Type": "AWS::EC2::VPCGatewayAttachment",
        "Properties": {
            "VpcId": _CFNTag("!Ref", "Vpc"),
            "InternetGatewayId": _CFNTag("!Ref", "InternetGateway"),
        },
    }
    resources["PublicRouteTable"] = {
        "Type": "AWS::EC2::RouteTable",
        "Properties": {"VpcId": _CFNTag("!Ref", "Vpc")},
    }
    resources["PublicDefaultRoute"] = {
        "Type": "AWS::EC2::Route",
        "DependsOn": "VpcGatewayAttachment",
        "Properties": {
            "RouteTableId": _CFNTag("!Ref", "PublicRouteTable"),
            "DestinationCidrBlock": "0.0.0.0/0",
            "GatewayId": _CFNTag("!Ref", "InternetGateway"),
        },
    }
    resources["PrivateRouteTable"] = {
        "Type": "AWS::EC2::RouteTable",
        "Properties": {"VpcId": _CFNTag("!Ref", "Vpc")},
    }

    pub_subnets: list[Any] = []
    priv_subnets: list[Any] = []
    for idx, (az_suffix, pub_cidr, priv_cidr) in enumerate(
        [("A", "10.42.1.0/24", "10.42.11.0/24"), ("B", "10.42.2.0/24", "10.42.12.0/24")]
    ):
        pub_id = f"PublicSubnet{az_suffix}"
        priv_id = f"PrivateSubnet{az_suffix}"
        az = f"{region}{'a' if idx == 0 else 'b'}"
        resources[pub_id] = {
            "Type": "AWS::EC2::Subnet",
            "Properties": {
                "VpcId": _CFNTag("!Ref", "Vpc"),
                "AvailabilityZone": az,
                "CidrBlock": pub_cidr,
                "MapPublicIpOnLaunch": True,
            },
        }
        resources[f"{pub_id}RouteAssoc"] = {
            "Type": "AWS::EC2::SubnetRouteTableAssociation",
            "Properties": {
                "SubnetId": _CFNTag("!Ref", pub_id),
                "RouteTableId": _CFNTag("!Ref", "PublicRouteTable"),
            },
        }
        resources[priv_id] = {
            "Type": "AWS::EC2::Subnet",
            "Properties": {
                "VpcId": _CFNTag("!Ref", "Vpc"),
                "AvailabilityZone": az,
                "CidrBlock": priv_cidr,
            },
        }
        resources[f"{priv_id}RouteAssoc"] = {
            "Type": "AWS::EC2::SubnetRouteTableAssociation",
            "Properties": {
                "SubnetId": _CFNTag("!Ref", priv_id),
                "RouteTableId": _CFNTag("!Ref", "PrivateRouteTable"),
            },
        }
        pub_subnets.append(_CFNTag("!Ref", pub_id))
        priv_subnets.append(_CFNTag("!Ref", priv_id))

    if vpc_comp.config.get("nat_gateway"):
        resources["NatEip"] = {
            "Type": "AWS::EC2::EIP",
            "DependsOn": "VpcGatewayAttachment",
            "Properties": {"Domain": "vpc"},
        }
        resources["NatGateway"] = {
            "Type": "AWS::EC2::NatGateway",
            "Properties": {
                "AllocationId": _CFNTag("!GetAtt", "NatEip.AllocationId"),
                "SubnetId": _CFNTag("!Ref", "PublicSubnetA"),
            },
        }
        resources["PrivateDefaultRoute"] = {
            "Type": "AWS::EC2::Route",
            "Properties": {
                "RouteTableId": _CFNTag("!Ref", "PrivateRouteTable"),
                "DestinationCidrBlock": "0.0.0.0/0",
                "NatGatewayId": _CFNTag("!Ref", "NatGateway"),
            },
        }

    return _CFNTag("!Ref", "Vpc"), pub_subnets, priv_subnets


def _component_to_cfn_resources(
    comp: Component,
    logical_map: dict[str, str],
    *,
    use_sam: bool,
    vpc_ref: Any | None,
    public_subnets: Any | None,
    private_subnets: Any | None,
    alb_sg_id: str | None,
    service_sg_id: str | None,
    target_group_id: str | None,
    alb_listener_id: str | None,
    s3_bucket_id: str | None,
    lambda_role_id: str | None,
    ecs_binding: EcsBinding | None = None,
    alb_logical_id: str | None = None,
    rollback_alarm_names: list[str] | None = None,
) -> dict[str, dict[str, Any]]:
    lid = logical_map[comp.id]
    deps = [
        logical_map[d]
        for d in comp.depends_on
        if d in logical_map and (logical_map[d] != "Vpc" or d == "vpc")
    ]
    # Filter out Vpc when external mode did not emit Vpc resource
    if vpc_ref is not None and isinstance(vpc_ref, _CFNTag) and vpc_ref.value == "ExistingVpcId":
        deps = [d for d in deps if d != "Vpc"]
    base_kwargs: dict[str, Any] = {"DependsOn": deps} if deps else {}

    if comp.type == ComponentType.ALB:
        out: dict[str, dict[str, Any]] = {
            lid: {
                "Type": "AWS::ElasticLoadBalancingV2::LoadBalancer",
                **base_kwargs,
                "Properties": {
                    "Scheme": str(comp.config.get("scheme") or "internet-facing"),
                    "Type": "application",
                    "IpAddressType": "ipv4",
                    **({"Subnets": public_subnets} if public_subnets is not None else {}),
                    **({"SecurityGroups": [_CFNTag("!Ref", alb_sg_id)]} if alb_sg_id else {}),
                },
            }
        }
        if target_group_id and vpc_ref is not None:
            out[target_group_id] = {
                "Type": "AWS::ElasticLoadBalancingV2::TargetGroup",
                "Properties": {
                    "VpcId": vpc_ref,
                    "Port": int(str(comp.config.get("target_port") or 8000)),
                    "Protocol": "HTTP",
                    "TargetType": "ip",
                    "HealthCheckPath": health_path(comp),
                },
            }
        if alb_listener_id and target_group_id:
            out[alb_listener_id] = {
                "Type": "AWS::ElasticLoadBalancingV2::Listener",
                "Properties": {
                    "LoadBalancerArn": _CFNTag("!Ref", lid),
                    "Port": 80,
                    "Protocol": "HTTP",
                    "DefaultActions": [
                        {"Type": "forward", "TargetGroupArn": _CFNTag("!Ref", target_group_id)}
                    ],
                },
            }
        return out

    if comp.type == ComponentType.ECS_SERVICE:
        port = int(str(comp.config.get("port") or 8000))
        cpu = str(comp.config.get("cpu") or 256)
        mem = str(comp.config.get("memory") or 512)
        count = int(str(comp.config.get("desired_count") or 1))
        if ecs_binding is None:
            raise ValueError("Missing ECS deployment binding")
        cluster_id = f"{lid}Cluster"
        td_id = f"{lid}TaskDef"
        exec_role_id = f"{lid}ExecutionRole"
        svc_deps = [*deps, cluster_id, td_id]
        if alb_listener_id and ecs_binding.health_path is not None:
            svc_deps.append(alb_listener_id)

        min_healthy = int(str(comp.config.get("deployment_minimum_healthy_percent") or 100))
        max_percent = int(str(comp.config.get("deployment_maximum_percent") or 200))
        cb_rollback = bool(
            comp.config.get("circuit_breaker_rollback")
            if comp.config.get("circuit_breaker_rollback") is not None
            else True
        )
        svc_props: dict[str, Any] = {
            "ServiceName": ecs_binding.service,
            "Cluster": _CFNTag("!Ref", cluster_id),
            "TaskDefinition": _CFNTag("!Ref", td_id),
            "DesiredCount": count,
            "LaunchType": "FARGATE",
            "DeploymentConfiguration": {
                "MinimumHealthyPercent": min_healthy,
                "MaximumPercent": max_percent,
                **(
                    {"DeploymentCircuitBreaker": {"Enable": True, "Rollback": True}}
                    if cb_rollback
                    else {}
                ),
                **(
                    {
                        "Alarms": {
                            "AlarmNames": rollback_alarm_names,
                            "Enable": True,
                            "Rollback": True,
                        }
                    }
                    if rollback_alarm_names
                    else {}
                ),
            },
        }
        if public_subnets is not None and service_sg_id:
            svc_props["NetworkConfiguration"] = {
                "AwsvpcConfiguration": {
                    "AssignPublicIp": "ENABLED",
                    "Subnets": public_subnets,
                    "SecurityGroups": [_CFNTag("!Ref", service_sg_id)],
                }
            }
        if target_group_id and ecs_binding.health_path is not None:
            svc_props["LoadBalancers"] = [
                {
                    "TargetGroupArn": _CFNTag("!Ref", target_group_id),
                    "ContainerName": comp.id,
                    "ContainerPort": port,
                }
            ]

        return {
            exec_role_id: {
                "Type": "AWS::IAM::Role",
                "Properties": {
                    "AssumeRolePolicyDocument": {
                        "Version": "2012-10-17",
                        "Statement": [
                            {
                                "Effect": "Allow",
                                "Principal": {"Service": "ecs-tasks.amazonaws.com"},
                                "Action": "sts:AssumeRole",
                            }
                        ],
                    },
                    "ManagedPolicyArns": [
                        "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
                    ],
                },
            },
            cluster_id: {
                "Type": "AWS::ECS::Cluster",
                "Properties": {"ClusterName": ecs_binding.cluster},
            },
            td_id: {
                "Type": "AWS::ECS::TaskDefinition",
                "Properties": {
                    "Family": comp.id,
                    "NetworkMode": "awsvpc",
                    "RequiresCompatibilities": ["FARGATE"],
                    "Cpu": cpu,
                    "Memory": mem,
                    **(
                        {
                            "EphemeralStorage": {
                                "SizeInGiB": int(str(comp.config["ephemeral_storage_gb"]))
                            }
                        }
                        if comp.config.get("ephemeral_storage_gb") is not None
                        else {}
                    ),
                    "RuntimePlatform": {
                        "CpuArchitecture": ecs_binding.architecture,
                        "OperatingSystemFamily": "LINUX",
                    },
                    "ExecutionRoleArn": _CFNTag("!GetAtt", f"{exec_role_id}.Arn"),
                    "ContainerDefinitions": [
                        {
                            "Name": comp.id,
                            "Image": {
                                "Fn::If": [
                                    f"Use{lid}ImageDigest",
                                    _CFNTag("!Ref", ecs_binding.image_digest_parameter(lid)),
                                    _CFNTag(
                                        "!Sub",
                                        "${AWS::AccountId}.dkr.ecr.${AWS::Region}.${AWS::URLSuffix}/"
                                        + ecs_binding.repository
                                        + ":${"
                                        + ecs_binding.image_parameter(lid)
                                        + "}",
                                    ),
                                ]
                            },
                            "PortMappings": [{"ContainerPort": port, "Protocol": "tcp"}],
                        }
                    ],
                },
            },
            lid: {
                "Type": "AWS::ECS::Service",
                "DependsOn": svc_deps,
                "Properties": svc_props,
            },
        }

    if comp.type == ComponentType.RDS:
        engine = str(comp.config.get("engine") or "postgres")
        if "aurora" in engine.lower():
            return {
                lid: {
                    "Type": "AWS::RDS::DBCluster",
                    **base_kwargs,
                    "Properties": {
                        "Engine": "aurora-postgresql",
                        "MasterUsername": "cloudpilot",
                        "MasterUserPassword": _CFNTag("!Ref", "DBMasterPassword"),
                        "StorageEncrypted": True,
                    },
                }
            }
        return {
            lid: {
                "Type": "AWS::RDS::DBInstance",
                **base_kwargs,
                "Properties": {
                    "Engine": "postgres" if engine == "postgresql" else engine,
                    "DBInstanceClass": _CFNTag("!Ref", "DBInstanceClass"),
                    "AllocatedStorage": str(comp.config.get("storage_gb") or 20),
                    "StorageType": "gp3",
                    "MultiAZ": _CFNTag("!Ref", "MultiAZ"),
                    "MasterUsername": "cloudpilot",
                    "MasterUserPassword": _CFNTag("!Ref", "DBMasterPassword"),
                    "StorageEncrypted": True,
                },
            }
        }

    if comp.type == ComponentType.ELASTICACHE:
        engine = str(comp.config.get("engine") or "redis").lower()
        node_type = str(comp.config.get("node_type") or "cache.t4g.micro")
        multi_az = bool(comp.config.get("multi_az"))
        num_nodes = max(1, int(str(comp.config.get("num_cache_nodes") or (2 if multi_az else 1))))
        cache_port = 11211 if engine == "memcached" else 6379
        cache_out: dict[str, dict[str, Any]] = {}
        if vpc_ref is not None and private_subnets is not None:
            cache_sg_id = f"{lid}SecurityGroup"
            cache_subnet_id = f"{lid}SubnetGroup"
            cache_ingress: dict[str, Any] = {
                "IpProtocol": "tcp",
                "FromPort": cache_port,
                "ToPort": cache_port,
            }
            if service_sg_id:
                cache_ingress["SourceSecurityGroupId"] = _CFNTag("!Ref", service_sg_id)
            else:
                cache_ingress["CidrIp"] = "10.42.0.0/16"
            cache_out[cache_sg_id] = {
                "Type": "AWS::EC2::SecurityGroup",
                "Properties": {
                    "GroupDescription": f"ElastiCache {engine} security group",
                    "VpcId": vpc_ref,
                    "SecurityGroupIngress": [cache_ingress],
                },
            }
            cache_out[cache_subnet_id] = {
                "Type": "AWS::ElastiCache::SubnetGroup",
                "Properties": {
                    "Description": f"Private subnets for {comp.id}",
                    "SubnetIds": private_subnets,
                },
            }
        if engine == "redis" and (multi_az or num_nodes > 1):
            rg_props: dict[str, Any] = {
                "ReplicationGroupDescription": f"CloudPilot Multi-AZ Redis for {comp.id}",
                "Engine": "redis",
                "CacheNodeType": node_type,
                "NumCacheClusters": max(2, num_nodes),
                "AutomaticFailoverEnabled": True,
                "MultiAZEnabled": True,
                "AtRestEncryptionEnabled": True,
                "TransitEncryptionEnabled": True,
            }
            if vpc_ref is not None and private_subnets is not None:
                rg_props["CacheSubnetGroupName"] = _CFNTag("!Ref", f"{lid}SubnetGroup")
                rg_props["SecurityGroupIds"] = [_CFNTag("!Ref", f"{lid}SecurityGroup")]
            cache_out[lid] = {
                "Type": "AWS::ElastiCache::ReplicationGroup",
                **base_kwargs,
                "Properties": rg_props,
            }
        else:
            cc_props: dict[str, Any] = {
                "Engine": engine,
                "CacheNodeType": node_type,
                "NumCacheNodes": num_nodes,
            }
            if vpc_ref is not None and private_subnets is not None:
                cc_props["CacheSubnetGroupName"] = _CFNTag("!Ref", f"{lid}SubnetGroup")
                cc_props["VpcSecurityGroupIds"] = [_CFNTag("!Ref", f"{lid}SecurityGroup")]
            cache_out[lid] = {
                "Type": "AWS::ElastiCache::CacheCluster",
                **base_kwargs,
                "Properties": cc_props,
            }
        return cache_out

    if comp.type == ComponentType.LAMBDA:
        raw_rt = str(comp.config.get("runtime") or "python3.12").lower()
        rt_map = {
            "python": "python3.12",
            "node": "nodejs20.x",
            "nodejs": "nodejs20.x",
            "javascript": "nodejs20.x",
            "typescript": "nodejs20.x",
            "go": "provided.al2023",
            "java": "java21",
        }
        runtime = rt_map.get(raw_rt, raw_rt)
        if use_sam:
            return {
                lid: {
                    "Type": "AWS::Serverless::Function",
                    **base_kwargs,
                    "Properties": {
                        "Runtime": runtime,
                        "Handler": "app.handler",
                        "CodeUri": "./src",
                        "MemorySize": int(str(comp.config.get("memory_mb") or 512)),
                    },
                }
            }
        role_ref = (
            _CFNTag("!GetAtt", f"{lambda_role_id}.Arn")
            if lambda_role_id
            else _CFNTag("!Ref", "LambdaExecutionRoleArn")
        )
        return {
            lid: {
                "Type": "AWS::Lambda::Function",
                **base_kwargs,
                "Properties": {
                    "Runtime": runtime,
                    "Handler": "app.handler",
                    "Role": role_ref,
                    "MemorySize": int(str(comp.config.get("memory_mb") or 512)),
                    "Code": {"ZipFile": "def handler(event, context): return {'statusCode': 200}"},
                },
            }
        }

    if comp.type == ComponentType.S3:
        return {
            lid: {
                "Type": "AWS::S3::Bucket",
                **base_kwargs,
                "Properties": {
                    "PublicAccessBlockConfiguration": {
                        "BlockPublicAcls": True,
                        "BlockPublicPolicy": True,
                        "IgnorePublicAcls": True,
                        "RestrictPublicBuckets": True,
                    }
                },
            }
        }

    if comp.type == ComponentType.EFS:
        perf_mode = str(comp.config.get("performance_mode") or "generalPurpose")
        tput_mode = str(comp.config.get("throughput_mode") or "bursting")
        efs_out: dict[str, dict[str, Any]] = {
            lid: {
                "Type": "AWS::EFS::FileSystem",
                **base_kwargs,
                "Properties": {
                    "Encrypted": True,
                    "PerformanceMode": perf_mode,
                    "ThroughputMode": tput_mode,
                },
            }
        }
        if vpc_ref is not None:
            efs_sg_id = f"{lid}SecurityGroup"
            efs_ingress: dict[str, Any] = {
                "IpProtocol": "tcp",
                "FromPort": 2049,
                "ToPort": 2049,
            }
            if service_sg_id:
                efs_ingress["SourceSecurityGroupId"] = _CFNTag("!Ref", service_sg_id)
            else:
                efs_ingress["CidrIp"] = "10.42.0.0/16"
            efs_out[efs_sg_id] = {
                "Type": "AWS::EC2::SecurityGroup",
                "Properties": {
                    "GroupDescription": f"EFS NFS security group for {comp.id}",
                    "VpcId": vpc_ref,
                    "SecurityGroupIngress": [efs_ingress],
                },
            }
            if isinstance(private_subnets, list):
                for idx, sub_ref in enumerate(private_subnets):
                    efs_out[f"{lid}MountTarget{idx + 1}"] = {
                        "Type": "AWS::EFS::MountTarget",
                        "Properties": {
                            "FileSystemId": _CFNTag("!Ref", lid),
                            "SubnetId": sub_ref,
                            "SecurityGroups": [_CFNTag("!Ref", efs_sg_id)],
                        },
                    }
        return efs_out

    if comp.type == ComponentType.CLOUDFRONT:
        if comp.config.get("origin_type") == "alb" and alb_logical_id is not None:
            default_ttl = int(str(comp.config.get("default_ttl_sec") or 300))
            return {
                lid: {
                    "Type": "AWS::CloudFront::Distribution",
                    **base_kwargs,
                    "Properties": {
                        "DistributionConfig": {
                            "Enabled": True,
                            "Origins": [
                                {
                                    "Id": "AlbOrigin",
                                    "DomainName": _CFNTag("!GetAtt", f"{alb_logical_id}.DNSName"),
                                    "CustomOriginConfig": {
                                        "HTTPPort": 80,
                                        "HTTPSPort": 443,
                                        "OriginProtocolPolicy": "http-only",
                                    },
                                }
                            ],
                            "DefaultCacheBehavior": {
                                "TargetOriginId": "AlbOrigin",
                                "ViewerProtocolPolicy": "redirect-to-https",
                                "DefaultTTL": default_ttl,
                                "MinTTL": 0,
                                "MaxTTL": 86400,
                                "ForwardedValues": {
                                    "QueryString": True,
                                    "Cookies": {"Forward": "all"},
                                },
                            },
                        }
                    },
                }
            }
        oac_id = f"{lid}OAC"
        domain = (
            _CFNTag("!GetAtt", f"{s3_bucket_id}.RegionalDomainName")
            if s3_bucket_id
            else "example.s3.amazonaws.com"
        )
        return {
            oac_id: {
                "Type": "AWS::CloudFront::OriginAccessControl",
                "Properties": {
                    "OriginAccessControlConfig": {
                        "Name": f"{comp.id}-oac",
                        "OriginAccessControlOriginType": "s3",
                        "SigningBehavior": "always",
                        "SigningProtocol": "sigv4",
                    }
                },
            },
            lid: {
                "Type": "AWS::CloudFront::Distribution",
                **base_kwargs,
                "Properties": {
                    "DistributionConfig": {
                        "Enabled": True,
                        "Origins": [
                            {
                                "Id": "S3Origin",
                                "DomainName": domain,
                                "OriginAccessControlId": _CFNTag("!GetAtt", f"{oac_id}.Id"),
                                "S3OriginConfig": {"OriginAccessIdentity": ""},
                            }
                        ],
                        "DefaultCacheBehavior": {
                            "TargetOriginId": "S3Origin",
                            "ViewerProtocolPolicy": "redirect-to-https",
                            "ForwardedValues": {"QueryString": False},
                        },
                    }
                },
            },
        }

    if comp.type == ComponentType.ECR:
        return {
            lid: {
                "Type": "AWS::ECR::Repository",
                **base_kwargs,
                "Properties": {
                    "RepositoryName": comp.id,
                    "ImageTagMutability": str(
                        comp.config.get("image_tag_mutability") or "IMMUTABLE"
                    ),
                    "ImageScanningConfiguration": {"ScanOnPush": True},
                },
            }
        }

    if comp.type == ComponentType.SECRETS_MANAGER:
        return {
            lid: {
                "Type": "AWS::SecretsManager::Secret",
                **base_kwargs,
                "Properties": {"Name": f"cloudpilot/{comp.id}"},
            }
        }

    if comp.type == ComponentType.CLOUDWATCH:
        return {
            lid: {
                "Type": "AWS::Logs::LogGroup",
                **base_kwargs,
                "Properties": {
                    "RetentionInDays": int(str(comp.config.get("retention_days") or 14))
                },
            }
        }

    if comp.type == ComponentType.SQS:
        return {
            lid: {
                "Type": "AWS::SQS::Queue",
                **base_kwargs,
                "Properties": {
                    "VisibilityTimeout": int(str(comp.config.get("visibility_timeout_sec") or 30))
                },
            }
        }

    if comp.type == ComponentType.ROUTE53:
        return {
            lid: {
                "Type": "AWS::Route53::HostedZone",
                **base_kwargs,
                "Properties": {"Name": str(comp.config.get("domain") or "example.internal")},
            }
        }

    if comp.config.get("kind") == "apigateway_http":
        return {
            lid: {
                "Type": "AWS::ApiGatewayV2::Api",
                **base_kwargs,
                "Properties": {
                    "Name": f"{comp.id}-http-api",
                    "ProtocolType": "HTTP",
                },
            }
        }

    if comp.config.get("kind") == "dynamodb":
        return {
            lid: {
                "Type": "AWS::DynamoDB::Table",
                **base_kwargs,
                "Properties": {
                    "BillingMode": "PAY_PER_REQUEST",
                    "AttributeDefinitions": [{"AttributeName": "pk", "AttributeType": "S"}],
                    "KeySchema": [{"AttributeName": "pk", "KeyType": "HASH"}],
                },
            }
        }

    if comp.type == ComponentType.NGINX:
        return {
            lid: {
                "Type": "AWS::EC2::SecurityGroup",
                **base_kwargs,
                "Properties": {
                    "GroupDescription": "Nginx reverse proxy HTTP/HTTPS ingress security group",
                    **({"VpcId": vpc_ref} if vpc_ref is not None else {}),
                    "SecurityGroupIngress": [
                        {"IpProtocol": "tcp", "FromPort": 80, "ToPort": 80, "CidrIp": "0.0.0.0/0"},
                        {
                            "IpProtocol": "tcp",
                            "FromPort": 443,
                            "ToPort": 443,
                            "CidrIp": "0.0.0.0/0",
                        },
                    ],
                },
            }
        }

    root_gb = int(str(comp.config.get("root_volume_size_gb") or 20))
    return {
        lid: {
            "Type": "AWS::EC2::Instance",
            **base_kwargs,
            "Properties": {
                "InstanceType": str(comp.config.get("instance_type") or "t4g.micro"),
                "ImageId": _CFNTag("!Ref", "AmiId"),
                "BlockDeviceMappings": [
                    {
                        "DeviceName": "/dev/xvda",
                        "Ebs": {
                            "VolumeType": "gp3",
                            "VolumeSize": root_gb,
                            "Encrypted": True,
                        },
                    }
                ],
            },
        }
    }


def generate_cfn_template(
    plan: ArchitecturePlan,
    *,
    use_sam: bool = False,
    network_mode: NetworkMode = "managed",
) -> str:
    """Convert an ArchitecturePlan into a CloudFormation or AWS SAM YAML template."""
    logical_map = {
        c.id: ("Vpc" if c.type == ComponentType.VPC else _pascal_id(c.id)) for c in plan.components
    }
    parameters: dict[str, Any] = {}
    resources: dict[str, dict[str, Any]] = {}
    outputs: dict[str, dict[str, Any]] = {}

    vpc_comp = next((c for c in plan.components if c.type == ComponentType.VPC), None)
    has_alb = any(c.type == ComponentType.ALB for c in plan.components)
    has_ecs = any(c.type == ComponentType.ECS_SERVICE for c in plan.components)
    has_lambda = any(c.type == ComponentType.LAMBDA for c in plan.components)
    s3_comp = next((c for c in plan.components if c.type == ComponentType.S3), None)

    vpc_ref: Any | None = None
    public_subnets: Any | None = None
    private_subnets: Any | None = None

    if vpc_comp is not None:
        if network_mode == "managed":
            vpc_ref, public_subnets, private_subnets = _emit_managed_network(
                resources, vpc_comp, plan.region
            )
        else:
            parameters["ExistingVpcId"] = {
                "Type": "AWS::EC2::VPC::Id",
                "Description": "Existing VPC ID for deployment.",
            }
            parameters["ExistingSubnetIds"] = {
                "Type": "List<AWS::EC2::Subnet::Id>",
                "Description": "Existing subnet IDs in at least 2 AZs.",
            }
            vpc_ref = _CFNTag("!Ref", "ExistingVpcId")
            public_subnets = _CFNTag("!Ref", "ExistingSubnetIds")
            private_subnets = _CFNTag("!Ref", "ExistingSubnetIds")

    alb_sg_id = "AlbSecurityGroup" if (has_alb and vpc_ref is not None) else None
    service_sg_id = "ServiceSecurityGroup" if (has_ecs and vpc_ref is not None) else None
    target_group_id = "AlbTargetGroup" if (has_alb and vpc_ref is not None) else None
    alb_listener_id = "AlbListener" if (has_alb and vpc_ref is not None) else None

    if alb_sg_id and vpc_ref is not None:
        parameters["AllowedIngressCidr"] = {
            "Type": "String",
            "Default": "0.0.0.0/0",
            "Description": "CIDR allowed to reach the Application Load Balancer.",
        }
        resources[alb_sg_id] = {
            "Type": "AWS::EC2::SecurityGroup",
            "Properties": {
                "GroupDescription": "ALB ingress security group",
                "VpcId": vpc_ref,
                "SecurityGroupIngress": [
                    {
                        "IpProtocol": "tcp",
                        "FromPort": 80,
                        "ToPort": 80,
                        "CidrIp": _CFNTag("!Ref", "AllowedIngressCidr"),
                    }
                ],
                "SecurityGroupEgress": [
                    {"IpProtocol": "-1", "CidrIp": "0.0.0.0/0", "Description": "Allow outbound"}
                ],
            },
        }
    if service_sg_id and vpc_ref is not None:
        ecs_comp = next((c for c in plan.components if c.type == ComponentType.ECS_SERVICE), None)
        app_port = int(str(ecs_comp.config.get("port") or 8000)) if ecs_comp else 8000
        ingress_rule: dict[str, Any] = {
            "IpProtocol": "tcp",
            "FromPort": app_port,
            "ToPort": app_port,
        }
        if alb_sg_id:
            ingress_rule["SourceSecurityGroupId"] = _CFNTag("!Ref", alb_sg_id)
        else:
            ingress_rule["CidrIp"] = "10.42.0.0/16"
        resources[service_sg_id] = {
            "Type": "AWS::EC2::SecurityGroup",
            "Properties": {
                "GroupDescription": "Least-privilege ECS service security group",
                "VpcId": vpc_ref,
                "SecurityGroupIngress": [ingress_rule],
                "SecurityGroupEgress": [
                    {"IpProtocol": "-1", "CidrIp": "0.0.0.0/0", "Description": "Allow outbound"}
                ],
            },
        }

    lambda_role_id: str | None = None
    if has_lambda and not use_sam:
        lambda_role_id = "LambdaExecutionRole"
        resources[lambda_role_id] = {
            "Type": "AWS::IAM::Role",
            "Properties": {
                "AssumeRolePolicyDocument": {
                    "Version": "2012-10-17",
                    "Statement": [
                        {
                            "Effect": "Allow",
                            "Principal": {"Service": "lambda.amazonaws.com"},
                            "Action": "sts:AssumeRole",
                        }
                    ],
                },
                "ManagedPolicyArns": [
                    "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
                ],
            },
        }

    if has_ecs:
        ecs_comp = next(c for c in plan.components if c.type == ComponentType.ECS_SERVICE)
        min_cap = int(
            str(ecs_comp.config.get("min_capacity") or ecs_comp.config.get("desired_count") or 1)
        )
        max_cap = int(str(ecs_comp.config.get("max_capacity") or max(min_cap, 2)))
        parameters["MinCapacity"] = {
            "Type": "Number",
            "Default": min_cap,
            "MinValue": 1,
            "Description": "Minimum ECS task capacity.",
        }
        parameters["MaxCapacity"] = {
            "Type": "Number",
            "Default": max_cap,
            "MinValue": 1,
            "Description": "Maximum ECS task capacity for auto-scaling.",
        }

    rds_comp = next((c for c in plan.components if c.type == ComponentType.RDS), None)
    if rds_comp is not None:
        parameters["DBMasterPassword"] = {
            "Type": "String",
            "NoEcho": True,
            "MinLength": 8,
            "Description": "Master password for RDS/Aurora (injected at deploy time).",
        }
        if "aurora" not in str(rds_comp.config.get("engine") or "").lower():
            parameters["DBInstanceClass"] = {
                "Type": "String",
                "Default": str(rds_comp.config.get("instance_class") or "db.t4g.micro"),
                "Description": "RDS DB instance class derived from WorkloadProfile.",
            }
            multi_az_default = (
                "true"
                if (
                    rds_comp.config.get("multi_az")
                    or (
                        plan.workload_profile is not None
                        and plan.workload_profile.availability_target >= 99.95
                    )
                )
                else "false"
            )
            parameters["MultiAZ"] = {
                "Type": "String",
                "AllowedValues": ["true", "false"],
                "Default": multi_az_default,
                "Description": "Enable Multi-AZ deployment for high availability.",
            }
    if any(
        c.type == ComponentType.EC2
        or (
            c.type == ComponentType.OTHER
            and c.config.get("kind") not in {"apigateway_http", "dynamodb"}
        )
        for c in plan.components
    ):
        parameters["AmiId"] = {
            "Type": "AWS::SSM::Parameter::Value<AWS::EC2::Image::Id>",
            "Default": "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64",
        }

    parameters["Environment"] = {
        "Type": "String",
        "Default": "production",
        "AllowedValues": ["development", "staging", "production"],
    }
    conditions: dict[str, Any] = {}
    bindings = ecs_bindings(plan)
    for binding in bindings.values():
        lid = logical_map[binding.service]
        parameters[binding.image_parameter(lid)] = {
            "Type": "String",
            "Default": "latest",
            "AllowedPattern": "[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}",
        }
        digest_param = binding.image_digest_parameter(lid)
        parameters[digest_param] = {
            "Type": "String",
            "Default": "",
            "AllowedPattern": "(^$|^.+@sha256:[0-9a-f]{64}$)",
        }
        conditions[f"Use{lid}ImageDigest"] = {
            "Fn::Not": [{"Fn::Equals": [_CFNTag("!Ref", digest_param), ""]}]
        }

    s3_bucket_id = logical_map[s3_comp.id] if s3_comp else None
    alb_comp = next((c for c in plan.components if c.type == ComponentType.ALB), None)
    alb_logical_id = logical_map[alb_comp.id] if alb_comp else None
    dm = plan.deployment_manager
    rollback_alarm_names = (
        [a.alarm_name for a in dm.rollout_alarms if a.triggers_rollback] if dm is not None else []
    )
    for comp in plan.components:
        if comp.type == ComponentType.VPC:
            continue
        resources.update(
            _component_to_cfn_resources(
                comp,
                logical_map,
                use_sam=use_sam,
                vpc_ref=vpc_ref,
                public_subnets=public_subnets,
                private_subnets=private_subnets,
                alb_sg_id=alb_sg_id,
                service_sg_id=service_sg_id,
                target_group_id=target_group_id,
                alb_listener_id=alb_listener_id,
                s3_bucket_id=s3_bucket_id,
                lambda_role_id=lambda_role_id,
                ecs_binding=bindings.get(comp.id),
                alb_logical_id=alb_logical_id,
                rollback_alarm_names=rollback_alarm_names,
            )
        )
        lid = logical_map[comp.id]
        outputs[f"{lid}Ref"] = {
            "Description": f"Logical reference for {comp.id}",
            "Value": _CFNTag("!Ref", lid),
        }

    if dm is not None:
        for alarm in dm.rollout_alarms:
            alarm_lid = _pascal_id(alarm.alarm_name)
            stat_prop = "ExtendedStatistic" if alarm.statistic in {"p95", "p99"} else "Statistic"
            resources[alarm_lid] = {
                "Type": "AWS::CloudWatch::Alarm",
                "Properties": {
                    "AlarmName": alarm.alarm_name,
                    "AlarmDescription": alarm.rationale,
                    "Namespace": alarm.namespace,
                    "MetricName": alarm.metric_name,
                    stat_prop: alarm.statistic,
                    "ComparisonOperator": alarm.comparison_operator,
                    "Threshold": alarm.threshold,
                    "Period": alarm.period_sec,
                    "EvaluationPeriods": alarm.evaluation_periods,
                    "TreatMissingData": "notBreaching",
                },
            }

    if vpc_comp is not None and network_mode == "managed":
        outputs["VpcRef"] = {"Description": "Managed VPC ID", "Value": _CFNTag("!Ref", "Vpc")}

    doc: dict[str, Any] = {
        "AWSTemplateFormatVersion": "2010-09-09",
        "Description": f"CloudPilot generated stack for region {plan.region}",
    }
    if use_sam:
        doc["Transform"] = "AWS::Serverless-2016-10-31"
    if parameters:
        doc["Parameters"] = parameters
    if conditions:
        doc["Conditions"] = conditions
    doc["Resources"] = resources
    doc["Outputs"] = outputs

    return yaml.dump(doc, Dumper=_CFNDumper, sort_keys=False, default_flow_style=False)


def validate_cfn_template(template_yaml: str) -> TemplateValidationResult:
    """Validate CloudFormation/SAM YAML structure, DependsOn DAG, and optional cfn-lint."""
    issues: list[TemplateValidationIssue] = []
    try:
        doc = yaml.load(template_yaml, Loader=_CFNLoader)  # noqa: S506 - SafeLoader subclass
    except yaml.YAMLError as exc:
        return TemplateValidationResult(
            valid=False,
            format="cloudformation",
            validator="builtin",
            issues=[
                TemplateValidationIssue(
                    severity="ERROR",
                    code="YAML_PARSE_ERROR",
                    message=f"Invalid YAML syntax: {exc}",
                )
            ],
        )

    if not isinstance(doc, dict):
        return TemplateValidationResult(
            valid=False,
            format="cloudformation",
            validator="builtin",
            issues=[
                TemplateValidationIssue(
                    severity="ERROR",
                    code="INVALID_ROOT",
                    message="Template root must be a YAML mapping.",
                )
            ],
        )

    fmt: Literal["cloudformation", "sam"] = (
        "sam" if doc.get("Transform") == "AWS::Serverless-2016-10-31" else "cloudformation"
    )
    if str(doc.get("AWSTemplateFormatVersion", "")) != "2010-09-09":
        issues.append(
            TemplateValidationIssue(
                severity="ERROR",
                code="MISSING_FORMAT_VERSION",
                message="AWSTemplateFormatVersion must be '2010-09-09'.",
            )
        )

    resources = doc.get("Resources")
    if not isinstance(resources, dict) or not resources:
        issues.append(
            TemplateValidationIssue(
                severity="ERROR",
                code="EMPTY_RESOURCES",
                message="Resources mapping must be non-empty.",
            )
        )
        return TemplateValidationResult(valid=False, format=fmt, validator="builtin", issues=issues)

    known_resources = set(resources.keys())
    adj: dict[str, list[str]] = {rid: [] for rid in known_resources}
    for rid, body in resources.items():
        if not isinstance(body, dict) or not str(body.get("Type", "")).startswith("AWS::"):
            issues.append(
                TemplateValidationIssue(
                    severity="ERROR",
                    code="INVALID_RESOURCE_TYPE",
                    resource_id=rid,
                    message=f"Resource {rid} must declare an AWS::* Type.",
                )
            )
            continue
        deps = body.get("DependsOn", [])
        if isinstance(deps, str):
            deps = [deps]
        if isinstance(deps, list):
            for dep in deps:
                if dep not in known_resources:
                    issues.append(
                        TemplateValidationIssue(
                            severity="ERROR",
                            code="DANGLING_DEPENDS_ON",
                            resource_id=rid,
                            message=f"Resource {rid} DependsOn unknown resource {dep}.",
                        )
                    )
                else:
                    adj[rid].append(dep)

    visiting: set[str] = set()
    visited: set[str] = set()

    def _has_cycle(node: str) -> bool:
        if node in visiting:
            return True
        if node in visited:
            return False
        visiting.add(node)
        for nxt in adj.get(node, []):
            if _has_cycle(nxt):
                return True
        visiting.remove(node)
        visited.add(node)
        return False

    for rid in known_resources:
        if _has_cycle(rid):
            issues.append(
                TemplateValidationIssue(
                    severity="ERROR",
                    code="CYCLIC_DEPENDS_ON",
                    resource_id=rid,
                    message=f"Cycle detected in DependsOn involving {rid}.",
                )
            )
            break

    cfn_lint_ran = False
    validator_used: Literal["cfn-lint", "builtin"] = "builtin"
    cfn_lint_bin = shutil.which("cfn-lint")
    if cfn_lint_bin:
        cfn_lint_ran = True
        validator_used = "cfn-lint"
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir) / "template.yaml"
            tmp_path.write_text(template_yaml, encoding="utf-8")
            proc = subprocess.run(  # noqa: S603 - fixed binary path + temp YAML file
                [cfn_lint_bin, "--format", "parseable", str(tmp_path)],
                capture_output=True,
                text=True,
                timeout=20,
            )
            for line in proc.stdout.splitlines():
                if ":E" in line:
                    issues.append(
                        TemplateValidationIssue(
                            severity="ERROR",
                            code="CFN_LINT_ERROR",
                            message=line[:300],
                        )
                    )

    valid = not any(i.severity == "ERROR" for i in issues)
    return TemplateValidationResult(
        valid=valid,
        format=fmt,
        validator=validator_used,
        issues=issues,
        cfn_lint_ran=cfn_lint_ran,
    )


def build_deployment_artifact(
    plan: ArchitecturePlan,
    *,
    stack_name: str = "cloudpilot-app",
    use_sam: bool = False,
    network_mode: NetworkMode = "managed",
) -> DeploymentArtifact:
    """Generate and validate CloudFormation/SAM YAML plus exact non-executing deploy commands."""
    template_yaml = generate_cfn_template(plan, use_sam=use_sam, network_mode=network_mode)
    validation = validate_cfn_template(template_yaml)
    template_file = "template.yaml" if use_sam else "cloudformation.yaml"
    if use_sam:
        cmds = [
            f"sam validate --template-file {template_file} --region {plan.region}",
            (
                f"sam deploy --template-file {template_file} --stack-name {stack_name} "
                f"--region {plan.region} --capabilities CAPABILITY_IAM"
            ),
        ]
    else:
        cmds = [
            (
                f"aws cloudformation validate-template --template-body file://{template_file} "
                f"--region {plan.region}"
            ),
            (
                f"aws cloudformation deploy --template-file {template_file} "
                f"--stack-name {stack_name} --region {plan.region} --capabilities CAPABILITY_IAM"
            ),
        ]
    return DeploymentArtifact(
        format=validation.format,
        stack_name=stack_name,
        region=plan.region,
        network_mode=network_mode,
        template_yaml=template_yaml,
        validation=validation,
        deploy_commands=cmds,
    )
