"""The CloudFormation template a customer deploys once per AWS account (ADR-027/028/040).

It creates:
- a deploy role that only CloudPilot's principal may assume, and only with the account's
  External ID, capped by a permission boundary;
- the boundary itself, which every role a deployment creates must also carry (no escalation);
- a private, encrypted S3 bucket for state, saved plans and source archives waiting for a build;
- a CodeBuild project that turns one source archive into one image. It costs nothing until it runs.

The template is the same for everyone: what differs per account are its three parameters. That
makes it possible to publish it, link to it, and read it before trusting it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from textwrap import indent
from typing import Any
from urllib.parse import quote, urlencode

# 6: applications of many containers: names between them, one way out, buckets, shared folders, and
# a build that makes several images
VERSION = 6
ALARMS_SINCE = 3  # the version that lets deployments make topics for alarms
COSTS_SINCE = 4  # the version that lets us read costs, where the team turned that on
MANY_SINCE = 6
# Roles of the applications live here; deployments create, change and delete them.
APP_ROLE_PATH = "/cloudpilot/"
# The onboarding stack's own roles live elsewhere, so the deploy role can never touch its own trust
# policy, or give more rights to the build role, which has no boundary.
ROLE_PATH = "/cloudpilot-onboarding/"
ECS_EXECUTION_POLICY = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
BUILD_IMAGE = "aws/codebuild/standard:8.0"
VERSION_TAG = "cloudpilot:onboarding-version"


@dataclass(frozen=True)
class OnboardingNames:
    """Deterministic names for one connected account (suffix = 8 hex of our account row id)."""

    account_id: str
    suffix: str

    @property
    def stack_name(self) -> str:
        return f"cloudpilot-onboarding-{self.suffix}"

    @property
    def role_name(self) -> str:
        return f"CloudPilotDeployRole-{self.suffix}"

    @property
    def role_arn(self) -> str:
        return f"arn:aws:iam::{self.account_id}:role{ROLE_PATH}{self.role_name}"

    @property
    def boundary_name(self) -> str:
        return f"CloudPilotDeployBoundary-{self.suffix}"

    @property
    def boundary_arn(self) -> str:
        return f"arn:aws:iam::{self.account_id}:policy{ROLE_PATH}{self.boundary_name}"

    @property
    def state_bucket(self) -> str:
        return f"cloudpilot-state-{self.account_id}-{self.suffix}"

    @property
    def sites_bucket(self) -> str:
        return f"cloudpilot-sites-{self.account_id}-{self.suffix}"

    @property
    def build_project(self) -> str:
        return build_project(self.suffix)


def build_project(suffix: str) -> str:
    return f"cloudpilot-build-{suffix}"


def _sub(text: str) -> dict[str, str]:
    return {"Fn::Sub": text}


_IN_REGION = {"StringEquals": {"aws:RequestedRegion": {"Ref": "AWS::Region"}}}
_GLOBAL = {"StringEquals": {"aws:RequestedRegion": "us-east-1"}}
_ROLES = "arn:aws:iam::${AWS::AccountId}:role" + APP_ROLE_PATH + "*"
_BUCKET = "arn:aws:s3:::cloudpilot-state-${AWS::AccountId}-${Suffix}"
_SITES = "arn:aws:s3:::cloudpilot-sites-${AWS::AccountId}-${Suffix}"
_REPOSITORIES = "arn:aws:ecr:${AWS::Region}:${AWS::AccountId}:repository/cloudpilot/*"
_BUILD_PROJECT = "arn:aws:codebuild:${AWS::Region}:${AWS::AccountId}:project/cloudpilot-build-"


def _only_what_cloudpilot_created() -> dict[str, Any]:
    """The services above are shared with whatever else runs in the account. This denial wins over
    every permission: without CloudPilot's own tag, nothing can be changed or deleted."""
    in_account = "${AWS::Region}:${AWS::AccountId}:"
    return {
        "Sid": "NeverTouchOtherResources",
        "Effect": "Deny",
        "Action": [
            "rds:ModifyDBInstance",
            "rds:DeleteDBInstance",
            "rds:StopDBInstance",
            "elasticache:ModifyReplicationGroup",
            "elasticache:DeleteReplicationGroup",
            "ecs:UpdateService",
            "ecs:DeleteService",
            "ecs:DeleteCluster",
            "elasticloadbalancing:ModifyLoadBalancerAttributes",
            "elasticloadbalancing:DeleteLoadBalancer",
            "ec2:DeleteVpc",
            "logs:DeleteLogGroup",
            "elasticfilesystem:DeleteFileSystem",
            "cloudfront:UpdateDistribution",
            "cloudfront:DeleteDistribution",
        ],
        "Resource": [
            _sub(f"arn:aws:rds:{in_account}db:*"),
            _sub(f"arn:aws:elasticache:{in_account}replicationgroup:*"),
            _sub(f"arn:aws:ecs:{in_account}service/*"),
            _sub(f"arn:aws:ecs:{in_account}cluster/*"),
            _sub(f"arn:aws:elasticloadbalancing:{in_account}loadbalancer/*"),
            _sub(f"arn:aws:ec2:{in_account}vpc/*"),
            _sub(f"arn:aws:logs:{in_account}log-group:*"),
            _sub(f"arn:aws:elasticfilesystem:{in_account}file-system/*"),
            _sub("arn:aws:cloudfront::${AWS::AccountId}:distribution/*"),
        ],
        "Condition": {"StringNotEquals": {"aws:ResourceTag/cloudpilot:managed-by": "cloudpilot"}},
    }


def _allow(
    sid: str, action: str | list[str], resource: Any = "*", condition: Any = None
) -> dict[str, Any]:
    statement = {"Sid": sid, "Effect": "Allow", "Action": action, "Resource": resource}
    return {**statement, "Condition": condition} if condition else statement


def _deploy_permissions() -> list[dict[str, Any]]:
    """What deployments may do: the services of the stacks, in one region, plus CloudFront and
    certificates, which AWS runs from us-east-1. The same document is the boundary, and a managed
    policy holds at most 6,144 characters: keep statements short."""
    return [
        _allow(
            "Services",
            [
                "ec2:*Vpc*",
                "ec2:*Subnet*",
                "ec2:*SecurityGroup*",
                "ec2:*InternetGateway*",
                "ec2:*RouteTable*",
                "ec2:*Route",
                "ec2:*NatGateway",
                "ec2:*Address",
                "ec2:*NetworkInterface",
                "servicediscovery:*",
                "elasticfilesystem:*",
                "ec2:Describe*",
                "servicequotas:GetServiceQuota",
                "ec2:Get*PrefixList*",
                "ec2:CreateTags",
                "ec2:DeleteTags",
                "elasticloadbalancing:*",
                "ecs:*",
                "application-autoscaling:*",
                "rds:*",
                "elasticache:*",
                "logs:*",
                "tag:GetResources",
                "cloudwatch:*Alarm*",
                "cloudwatch:*Tag*",
                "cloudwatch:GetMetricData",
            ],
            condition=_IN_REGION,
        ),
        _allow(
            "Edge",
            [
                "cloudfront:*Distribution*",
                "cloudfront:*VpcOrigin*",
                "cloudfront:*Function*",
                "cloudfront:*OriginAccessControl*",
                "cloudfront:*Tag*",
                "acm:*Certificate",
                "cloudwatch:GetMetricData",
                "cloudwatch:*Alarm*",
                "cloudwatch:*Tag*",
                "tag:GetResources",
            ],
            condition=_GLOBAL,
        ),
        _allow("AlarmTopics", "sns:*", _sub("arn:aws:sns:*:${AWS::AccountId}:cp-*")),
        _allow(
            "Secrets",
            "secretsmanager:*",
            _sub("arn:aws:secretsmanager:${AWS::Region}:${AWS::AccountId}:secret:cloudpilot/*"),
        ),
        _allow("SecretsHelpers", "secretsmanager:GetRandomPassword"),
        _allow("Costs", "ce:GetCostAndUsage"),
        _allow(
            "KeysThroughServices",
            ["kms:DescribeKey", "kms:CreateGrant", "kms:Decrypt", "kms:GenerateDataKey*"],
            condition={"StringLike": {"kms:ViaService": _sub("*.${AWS::Region}.amazonaws.com")}},
        ),
        _allow(
            "ImagesRead",
            [
                "ecr:GetAuthorizationToken",
                "ecr:BatchGetImage",
                "ecr:GetDownloadUrlForLayer",
                "ecr:DescribeImages",
                "ecr:DescribeRepositories",
            ],
        ),
        _allow(
            "ImagesOwn",
            [
                "ecr:CreateRepository",
                "ecr:DeleteRepository",
                "ecr:BatchDeleteImage",
                "ecr:PutLifecyclePolicy",
                "ecr:TagResource",
            ],
            _sub(_REPOSITORIES),
        ),
        _allow(
            "Builds",
            ["codebuild:StartBuild", "codebuild:StopBuild", "codebuild:BatchGet*"],
            _sub(_BUILD_PROJECT + "${Suffix}"),
        ),
        _allow(
            "RolesWithBoundary",
            ["iam:CreateRole", "iam:PutRolePermissionsBoundary"],
            _sub(_ROLES),
            {"StringEquals": {"iam:PermissionsBoundary": _sub(_BOUNDARY_ARN)}},
        ),
        _allow(
            "Roles",
            [
                "iam:GetRole*",
                "iam:ListRole*",
                "iam:ListAttachedRolePolicies",
                "iam:ListInstanceProfilesForRole",
                "iam:DeleteRole",
                "iam:TagRole",
                "iam:UntagRole",
                "iam:PutRolePolicy",
                "iam:DeleteRolePolicy",
                "iam:UpdateAssumeRolePolicy",
            ],
            _sub(_ROLES),
        ),
        _allow(
            "OnlyTheEcsManagedPolicy",
            ["iam:AttachRolePolicy", "iam:DetachRolePolicy"],
            _sub(_ROLES),
            {"ArnEquals": {"iam:PolicyARN": ECS_EXECUTION_POLICY}},
        ),
        _allow(
            "PassRolesToEcsOnly",
            "iam:PassRole",
            _sub(_ROLES),
            {"StringEquals": {"iam:PassedToService": "ecs-tasks.amazonaws.com"}},
        ),
        _allow(
            "ServiceLinkedRoles",
            "iam:CreateServiceLinkedRole",
            condition={
                "StringEquals": {
                    "iam:AWSServiceName": [
                        "ecs.amazonaws.com",
                        "elasticloadbalancing.amazonaws.com",
                        "rds.amazonaws.com",
                        "elasticache.amazonaws.com",
                        "ecs.application-autoscaling.amazonaws.com",
                        "vpcorigin.cloudfront.amazonaws.com",
                        "elasticfilesystem.amazonaws.com",
                    ]
                }
            },
        ),
        _allow(
            "Bucket",
            [
                "s3:ListBucket",
                "s3:GetBucketVersioning",
                "s3:GetObject",
                "s3:PutObject",
                "s3:DeleteObject",
            ],
            [_sub(_BUCKET), _sub(_BUCKET + "/*"), _sub(_SITES), _sub(_SITES + "/*")],
        ),
        # of the applications; what is in them the deploy role may not read, see DeployRole
        _allow("AppBuckets", "s3:*", "arn:aws:s3:::cp-*"),
        _only_what_cloudpilot_created(),
    ]


_BOUNDARY_ARN = (
    "arn:aws:iam::${AWS::AccountId}:policy" + ROLE_PATH + "CloudPilotDeployBoundary-${Suffix}"
)

# Runs in the customer's account on the customer's own code. Every value comes from the build
# request; the archive is checked before anything in it is used.
BUILDSPEC = """version: 0.2
phases:
  pre_build:
    commands:
      - set -eu
      - aws s3 cp --only-show-errors "s3://$SOURCE_BUCKET/$SOURCE_KEY" /tmp/source.tar.gz
      - echo "$SOURCE_SHA256  /tmp/source.tar.gz" | sha256sum -c -
      - mkdir -p /tmp/src && tar -xzf /tmp/source.tar.gz -C /tmp/src
      - REGISTRY="${IMAGE%%/*}"
      - aws ecr get-login-password | docker login --username AWS --password-stdin "$REGISTRY"
      - |
        aws ecr-public get-login-password --region us-east-1 \\
          | docker login --username AWS --password-stdin public.ecr.aws \\
          || echo "Pulling base images without an account; AWS limits that by address."
  build:
    commands:
      - |
        if [ -n "${BUILD_SERVICES:-}" ]; then
          cat > /tmp/build_images.py <<'END_OF_SCRIPT'
@@build_images.py@@
        END_OF_SCRIPT
          exec python3 /tmp/build_images.py /tmp/src
        fi
        set --
        for name in $BUILD_ARGS; do set -- "$@" --build-arg "$name"; done
        docker build --progress plain --platform linux/amd64 -t "$IMAGE" \\
          -f "/tmp/src/$DOCKERFILE" "$@" "/tmp/src/$CONTEXT"
  post_build:
    commands:
      - test "$CODEBUILD_BUILD_SUCCEEDING" = 1
      - |
        set -eu
        if [ -n "${BUILD_SERVICES:-}" ]; then
          echo "every image is in the registry"
        elif [ "$OUTPUT" = image ]; then
          docker push --quiet "$IMAGE"
        else
          docker cp --quiet "$(docker create "$IMAGE"):$SITE_FILES" /tmp/site
          cat > /tmp/arrange_site.py <<'END_OF_SCRIPT'
@@arrange_site.py@@
        END_OF_SCRIPT
          FOLDER="$SITE_PREFIX/$(python3 /tmp/arrange_site.py /tmp/site /tmp/release)"
          publish() {
            aws s3 cp --recursive --only-show-errors "/tmp/release/$1" \\
              "s3://$SITE_BUCKET/$FOLDER/" --cache-control "public, $2"
          }
          publish hashed "max-age=31536000, immutable"
          publish named "max-age=0, must-revalidate"
          aws s3 cp --only-show-errors /tmp/release/manifest.json \\
            "s3://$SITE_BUCKET/manifests/$SITE_PREFIX/${IMAGE##*:}.json"
        fi
"""
for _script in ("arrange_site.py", "build_images.py"):
    # the YAML block removes eight spaces from every line, so the script arrives as it is
    BUILDSPEC = BUILDSPEC.replace(
        f"@@{_script}@@",
        indent(Path(__file__).with_name(_script).read_text(encoding="utf-8"), " " * 8),
    )


def _build_resources(tags: list[dict[str, str]]) -> dict[str, Any]:
    group = "/cloudpilot/build-${Suffix}"
    logs = "arn:aws:logs:${AWS::Region}:${AWS::AccountId}:log-group:" + group
    return {
        "BuildLogs": {
            "Type": "AWS::Logs::LogGroup",
            "Properties": {"LogGroupName": _sub(group), "RetentionInDays": 14, "Tags": tags},
        },
        "BuildRole": {
            "Type": "AWS::IAM::Role",
            "Properties": {
                "RoleName": _sub("CloudPilotBuildRole-${Suffix}"),
                "Path": ROLE_PATH,
                "AssumeRolePolicyDocument": {
                    "Version": "2012-10-17",
                    "Statement": [
                        {
                            "Effect": "Allow",
                            "Principal": {"Service": "codebuild.amazonaws.com"},
                            "Action": "sts:AssumeRole",
                            "Condition": {
                                "StringEquals": {"aws:SourceAccount": {"Ref": "AWS::AccountId"}}
                            },
                        }
                    ],
                },
                "Policies": [
                    {
                        "PolicyName": "build-one-image",
                        "PolicyDocument": {
                            "Version": "2012-10-17",
                            "Statement": [
                                _allow(
                                    "Logs",
                                    ["logs:CreateLogStream", "logs:PutLogEvents"],
                                    _sub(logs + ":*"),
                                ),
                                _allow("Source", "s3:GetObject", _sub(_BUCKET + "/builds/*")),
                                _allow("Sites", "s3:PutObject", _sub(_SITES + "/*")),
                                # signed in, base images from ECR Public have no pull limit
                                _allow(
                                    "Login",
                                    [
                                        "ecr:GetAuthorizationToken",
                                        "ecr-public:GetAuthorizationToken",
                                        "sts:GetServiceBearerToken",
                                    ],
                                ),
                                _allow(
                                    "Push",
                                    [
                                        "ecr:BatchCheckLayerAvailability",
                                        "ecr:BatchGetImage",
                                        "ecr:CompleteLayerUpload",
                                        "ecr:GetDownloadUrlForLayer",
                                        "ecr:InitiateLayerUpload",
                                        "ecr:PutImage",
                                        "ecr:UploadLayerPart",
                                    ],
                                    _sub(_REPOSITORIES),
                                ),
                            ],
                        },
                    }
                ],
                "Tags": tags,
            },
        },
        "BuildProject": {
            "Type": "AWS::CodeBuild::Project",
            "Properties": {
                "Name": _sub("cloudpilot-build-${Suffix}"),
                "Description": "Builds one container image from one CloudPilot source archive",
                "ServiceRole": {"Fn::GetAtt": ["BuildRole", "Arn"]},
                "Artifacts": {"Type": "NO_ARTIFACTS"},
                "Source": {"Type": "NO_SOURCE", "BuildSpec": BUILDSPEC},
                "Environment": {
                    "Type": "LINUX_CONTAINER",
                    "ComputeType": "BUILD_GENERAL1_MEDIUM",
                    "Image": BUILD_IMAGE,
                    "PrivilegedMode": True,  # docker needs it; the machine is discarded after
                },
                "Cache": {"Type": "LOCAL", "Modes": ["LOCAL_DOCKER_LAYER_CACHE"]},
                "TimeoutInMinutes": 30,
                "QueuedTimeoutInMinutes": 30,
                "LogsConfig": {
                    "CloudWatchLogs": {"Status": "ENABLED", "GroupName": {"Ref": "BuildLogs"}}
                },
                "Tags": [*tags, {"Key": VERSION_TAG, "Value": str(VERSION)}],
            },
        },
    }


def _private_bucket(name: str, purpose: str, rules: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "Type": "AWS::S3::Bucket",
        "DeletionPolicy": "Retain",
        "UpdateReplacePolicy": "Retain",
        "Properties": {
            "BucketName": _sub(name),
            "VersioningConfiguration": {"Status": "Enabled"},
            "BucketEncryption": {
                "ServerSideEncryptionConfiguration": [
                    {"ServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}
                ]
            },
            "PublicAccessBlockConfiguration": {
                "BlockPublicAcls": True,
                "BlockPublicPolicy": True,
                "IgnorePublicAcls": True,
                "RestrictPublicBuckets": True,
            },
            "OwnershipControls": {"Rules": [{"ObjectOwnership": "BucketOwnerEnforced"}]},
            "LifecycleConfiguration": {
                "Rules": [
                    {
                        "Id": "expire-old-versions",
                        "Status": "Enabled",
                        "NoncurrentVersionExpiration": {"NoncurrentDays": 30},
                    },
                    *rules,
                ]
            },
            "Tags": [{"Key": "cloudpilot:purpose", "Value": purpose}],
        },
    }


def _bucket_policy(bucket: str, arn: str, *allowed: dict[str, Any]) -> dict[str, Any]:
    return {
        "Type": "AWS::S3::BucketPolicy",
        "Properties": {
            "Bucket": {"Ref": bucket},
            "PolicyDocument": {
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Sid": "DenyPlainHttp",
                        "Effect": "Deny",
                        "Principal": "*",
                        "Action": "s3:*",
                        "Resource": [_sub(arn), _sub(arn + "/*")],
                        "Condition": {"Bool": {"aws:SecureTransport": "false"}},
                    },
                    *allowed,
                ],
            },
        },
    }


def _buckets() -> dict[str, Any]:
    """One for state, plans and sources; one for the files of static sites, which CloudFront
    reads. The public access block stays on: only this account's distributions get in."""
    archives = {  # CloudPilot deletes each archive after its build; this is the backstop
        "Id": "expire-source-archives",
        "Status": "Enabled",
        "Prefix": "builds/",
        "ExpirationInDays": 1,
        "NoncurrentVersionExpiration": {"NoncurrentDays": 1},
    }
    readers = {
        "Sid": "OwnDistributionsOnly",
        "Effect": "Allow",
        "Principal": {"Service": "cloudfront.amazonaws.com"},
        "Action": "s3:GetObject",
        "Resource": _sub(_SITES + "/*"),
        "Condition": {
            "ArnLike": {
                "aws:SourceArn": _sub("arn:aws:cloudfront::${AWS::AccountId}:distribution/*")
            }
        },
    }
    state, sites = _BUCKET.removeprefix("arn:aws:s3:::"), _SITES.removeprefix("arn:aws:s3:::")
    return {
        "StateBucket": _private_bucket(state, "state", [archives]),
        "StateBucketTlsOnly": _bucket_policy("StateBucket", _BUCKET),
        "SitesBucket": _private_bucket(sites, "sites", []),
        "SitesBucketReaders": _bucket_policy("SitesBucket", _SITES, readers),
    }


def render_template() -> str:
    permissions = {"Version": "2012-10-17", "Statement": _deploy_permissions()}
    tags = [{"Key": "cloudpilot:purpose", "Value": "onboarding"}]
    template = {
        "AWSTemplateFormatVersion": "2010-09-09",
        "Description": (
            f"CloudPilot onboarding v{VERSION}: a deploy role CloudPilot assumes with an External "
            "ID, its permission boundary, a private bucket, and a CodeBuild project."
        ),
        "Parameters": {
            "ExternalId": {
                "Type": "String",
                "MinLength": 32,
                "Description": "Identifies your CloudPilot connection. Filled in by CloudPilot.",
            },
            "PlatformPrincipal": {
                "Type": "String",
                "AllowedPattern": "arn:aws:(iam|sts)::[0-9]{12}:.+",
                "Description": "The only identity that may use the role. Filled in by CloudPilot.",
            },
            "Suffix": {
                "Type": "String",
                "AllowedPattern": "[0-9a-f]{8}",
                "Description": "Ends every name in this stack. Filled in by CloudPilot.",
            },
        },
        "Resources": {
            "DeployBoundary": {
                "Type": "AWS::IAM::ManagedPolicy",
                "Properties": {
                    "ManagedPolicyName": _sub("CloudPilotDeployBoundary-${Suffix}"),
                    "Path": ROLE_PATH,
                    "Description": "Limit for CloudPilot's deploy role and every role it creates",
                    "PolicyDocument": permissions,
                },
            },
            "DeployRole": {
                "Type": "AWS::IAM::Role",
                "Properties": {
                    "RoleName": _sub("CloudPilotDeployRole-${Suffix}"),
                    "Path": ROLE_PATH,
                    "PermissionsBoundary": {"Ref": "DeployBoundary"},
                    "ManagedPolicyArns": [{"Ref": "DeployBoundary"}],
                    "AssumeRolePolicyDocument": {
                        "Version": "2012-10-17",
                        "Statement": [
                            {
                                "Effect": "Allow",
                                "Principal": {"AWS": {"Ref": "PlatformPrincipal"}},
                                "Action": "sts:AssumeRole",
                                "Condition": {
                                    "StringEquals": {"sts:ExternalId": {"Ref": "ExternalId"}}
                                },
                            }
                        ],
                    },
                    "Policies": [
                        {
                            "PolicyName": "never-read-files-of-applications",
                            "PolicyDocument": {
                                "Version": "2012-10-17",
                                "Statement": [
                                    {
                                        "Effect": "Deny",
                                        "Action": ["s3:GetObject*", "s3:PutObject*"],
                                        "Resource": "arn:aws:s3:::cp-*/*",
                                    }
                                ],
                            },
                        }
                    ],
                    "Tags": tags,
                },
            },
            **_buckets(),
            **_build_resources(tags),
        },
        "Outputs": {
            "RoleArn": {"Value": {"Fn::GetAtt": ["DeployRole", "Arn"]}},
            "StateBucketName": {"Value": {"Ref": "StateBucket"}},
            "PermissionsBoundaryArn": {"Value": {"Ref": "DeployBoundary"}},
            "BuildProjectName": {"Value": {"Ref": "BuildProject"}},
        },
    }
    return json.dumps(template, indent=2) + "\n"


def parameters(names: OnboardingNames, external_id: str, principal: str) -> dict[str, str]:
    return {"ExternalId": external_id, "PlatformPrincipal": principal, "Suffix": names.suffix}


def quick_create_url(
    names: OnboardingNames,
    *,
    external_id: str,
    principal: str,
    region: str,
    template_url: str | None,
) -> str | None:
    """One link that opens AWS with everything filled in; the customer reads and presses Create.
    CloudFormation accepts only templates stored in S3, so it needs the published copy."""
    if not template_url:
        return None
    values = parameters(names, external_id, principal)
    query = urlencode(
        {
            "templateURL": template_url,
            "stackName": names.stack_name,
            **{f"param_{key}": value for key, value in values.items()},
        },
        quote_via=quote,
    )
    return (
        f"https://{region}.console.aws.amazon.com/cloudformation/home?region={region}"
        f"#/stacks/quickcreate?{query}"
    )
