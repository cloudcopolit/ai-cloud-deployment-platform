"""A small in-memory AWS. It answers the calls CloudPilot makes, and it checks permissions: a
session made with a session policy can use only the actions in it, and a session of the deploy role
only what the onboarding template grants. A call nobody granted fails here, not at a customer's."""

from __future__ import annotations

import io
import itertools
import json
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from fnmatch import fnmatchcase
from typing import Any

from botocore.exceptions import ClientError

from app.deploy.onboarding import VERSION, render_template

ACCOUNT = "333888905249"
REGION = "eu-west-1"
_PREFIX = {
    "elbv2": "elasticloadbalancing",
    "resourcegroupstaggingapi": "tag",
    "service-quotas": "servicequotas",
}
_ACTIONS = {
    ("rds", "describe_db_instances"): "rds:DescribeDBInstances",
    ("rds", "start_db_instance"): "rds:StartDBInstance",
    ("rds", "stop_db_instance"): "rds:StopDBInstance",
    ("s3", "head_bucket"): "s3:ListBucket",
    ("s3", "upload_file"): "s3:PutObject",
    ("s3", "download_file"): "s3:GetObject",
    ("s3", "generate_presigned_url"): "s3:PutObject",
    ("s3", "list_objects_v2"): "s3:ListBucket",
    ("s3", "delete_objects"): "s3:DeleteObject",
    ("ecr", "create_repository"): "ecr:CreateRepository",
}
_FREE = {"sts:GetCallerIdentity", "sts:AssumeRole"}


def aws_error(code: str, operation: str = "Call") -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": code}}, operation)


def _statements(document: dict[str, Any]) -> list[str]:
    actions: list[str] = []
    for statement in document["Statement"]:
        if statement["Effect"] == "Allow":
            listed = statement["Action"]
            actions += [listed] if isinstance(listed, str) else listed
    return actions


def deploy_role_actions() -> list[str]:
    boundary = json.loads(render_template())["Resources"]["DeployBoundary"]["Properties"]
    return _statements(boundary["PolicyDocument"])


class FakeAWS:
    """State shared by all sessions of one test."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.sessions: list[dict[str, Any]] = []
        self._ids = itertools.count(1)
        # what the account has
        self.secrets: dict[str, dict[str, Any]] = {}
        self.images: dict[str, dict[str, str]] = {}  # repository -> tag -> digest
        self.objects: dict[str, bytes] = {}
        self.certificates: dict[str, dict[str, Any]] = {}
        self.tagged: list[str] = []
        self.live: set[str] = set()
        self.builds: dict[str, dict[str, Any]] = {}
        self.tags_in_archive: list[str] = []  # of an application of many containers
        # what goes wrong
        self.build_status = "SUCCEEDED"
        self.build_phase = "BUILD"
        self.command_exit = 0
        self.rollout = "COMPLETED"
        self.enforce_external_id = True
        self.bucket_ok = True
        self.onboarding_version = str(VERSION)
        self.fail: dict[str, str] = {}  # action -> error code
        self.unhealthy: set[str] = set()  # services whose new version never works
        self.services: dict[str, dict[str, Any]] = {}  # ECS
        self.databases: dict[str, str] = {}  # name -> state
        self.suspended: dict[str, bool] = {}  # scalable target -> whether scaling sleeps
        self.networks, self.network_quota = 1, 5
        self.vcpu_quota = 6
        # by service: how many of the old copies had to stay, each time somebody said it
        self.keeps: dict[str, list[int]] = {}
        self.ends: dict[str, int] = {}  # by service: copies of the new version that ended
        self.said: list[tuple[float, str, str]] = []  # when, stream, text of a log line
        self.costs: dict[tuple[str, str], float] = {}  # (day, value of our tag) -> dollars
        self.numbers: dict[str, list[tuple[datetime, float]]] = {}  # metric -> its points
        self.edge = ["InProgress", "Deployed"]  # what CloudFront says, one answer after the other
        self.edge_open = True

    def service_named(self, name: str) -> dict[str, Any]:
        first = {"id": "ecs-0", "status": "PRIMARY", "rolloutState": "COMPLETED"}
        return self.services.setdefault(
            name,
            {
                "serviceName": name,
                "taskDefinition": "arn:td:none",
                "desiredCount": 0,
                "runningCount": 0,
                "deployments": [first],
            },
        )

    @property
    def service(self) -> dict[str, Any]:
        """The only service of a world that has one."""
        [service] = self.services.values()
        return service

    def install(self, monkeypatch: Any) -> None:
        from app.core.config import settings
        from app.deploy import aws

        monkeypatch.setattr(settings, "cloudpilot_aws_access_key_id", "test-key-id")
        monkeypatch.setattr(settings, "cloudpilot_aws_secret_access_key", "test-secret")
        monkeypatch.setattr(aws, "platform_session", lambda: FakeSession(self, REGION, ["*"]))
        monkeypatch.setattr(
            aws,
            "session_for",
            lambda creds, region: FakeSession(self, region, self._granted(creds.session_name)),
        )

    def _granted(self, session_name: str) -> list[str]:
        session = next(s for s in reversed(self.sessions) if s["RoleSessionName"] == session_name)
        role = deploy_role_actions()
        if "Policy" not in session:
            return role
        policy = _statements(json.loads(session["Policy"]))
        return [a for a in policy if any(fnmatchcase(a, granted) for granted in role)]

    def called(self, action: str) -> list[dict[str, Any]]:
        return [kwargs for name, kwargs in self.calls if name == action]

    def next_id(self) -> int:
        return next(self._ids)


class FakeSession:
    def __init__(self, aws: FakeAWS, region: str, granted: list[str]) -> None:
        self.aws, self.region_name, self.granted = aws, region, granted

    def client(self, service: str, region_name: str | None = None, **_: Any) -> FakeClient:
        return FakeClient(self, service, region_name or self.region_name)


class FakeClient:
    def __init__(self, session: FakeSession, service: str, region: str) -> None:
        self._session, self._service, self._region = session, service, region

    def __getattr__(self, operation: str) -> Callable[..., Any]:
        if operation.startswith("_"):
            raise AttributeError(operation)
        handler = getattr(type(self), f"_{self._service.replace('-', '_')}__{operation}", None)
        if handler is None and self._service in {
            *("ec2", "elbv2", "rds", "cloudfront", "iam", "elasticache"),
        }:
            handler = type(self)._exists
        if handler is None:
            raise AttributeError(f"FakeAWS has no {self._service}.{operation}")
        name = "".join(part.title() for part in operation.split("_"))
        action = _ACTIONS.get(
            (self._service, operation), f"{_PREFIX.get(self._service, self._service)}:{name}"
        )

        def call(*args: Any, **kwargs: Any) -> Any:
            aws = self._session.aws
            aws.calls.append((action, kwargs))
            if action not in _FREE and not any(
                fnmatchcase(action, granted) for granted in self._session.granted
            ):
                raise aws_error("AccessDenied", name)
            if action in aws.fail:
                raise aws_error(aws.fail[action], name)
            return handler(self, aws, *args, **kwargs)

        return call

    def _exists(self, aws: FakeAWS, **kw: Any) -> dict[str, Any]:
        """describe_* and get_* of one thing: it is in ``live``, or AWS says not found."""
        ((name, wanted),) = kw.items()
        value = wanted[0] if isinstance(wanted, list) else wanted
        if not any(value in arn for arn in aws.live):
            raise aws_error(f"{name}NotFound")
        plural = name.removesuffix("Ids").removesuffix("Arns") + "s"
        return {{"GroupIds": "SecurityGroups"}.get(name, plural): [{"id": value}]}

    def _cloudfront__get_distribution(self, aws: FakeAWS, **kw: Any) -> dict[str, Any]:
        if kw["Id"] != "EDGE1":
            return self._exists(aws, **kw)
        status = aws.edge.pop(0) if len(aws.edge) > 1 else aws.edge[0]
        return {"Distribution": {"Status": status}}

    def _cloudfront__get_distribution_config(self, aws: FakeAWS, Id: str) -> dict[str, Any]:
        return {"ETag": "E1", "DistributionConfig": {"Enabled": aws.edge_open, "Comment": Id}}

    def _cloudfront__update_distribution(self, aws: FakeAWS, **kw: Any) -> dict[str, Any]:
        assert kw["IfMatch"] == "E1"
        assert kw["DistributionConfig"]["Comment"] == kw["Id"]  # AWS wants all of it back
        aws.edge_open = kw["DistributionConfig"]["Enabled"]
        return {}

    # ───────────── limits of the account
    def _ec2__describe_vpcs(self, aws: FakeAWS, **kw: Any) -> dict[str, Any]:
        if "VpcIds" in kw:
            return self._exists(aws, **kw)
        return {"Vpcs": [{"VpcId": f"vpc-{n}"} for n in range(aws.networks)]}

    def _service_quotas__get_service_quota(self, aws: FakeAWS, **kw: str) -> dict[str, Any]:
        quotas = {
            ("vpc", "L-F678F1CE"): aws.network_quota,
            ("fargate", "L-3032A538"): aws.vcpu_quota,
        }
        return {"Quota": {"Value": float(quotas[kw["ServiceCode"], kw["QuotaCode"]])}}

    # ───────────── sts
    def _sts__assume_role(self, aws: FakeAWS, **kw: Any) -> dict[str, Any]:
        if "ExternalId" not in kw and aws.enforce_external_id:
            raise aws_error("AccessDenied", "AssumeRole")
        aws.sessions.append(kw)
        return {
            "Credentials": {
                "AccessKeyId": "ASIAFAKE",
                "SecretAccessKey": "secret-part",
                "SessionToken": "token-part",
                "Expiration": datetime.now(UTC) + timedelta(seconds=kw["DurationSeconds"]),
            }
        }

    def _sts__get_caller_identity(self, aws: FakeAWS) -> dict[str, str]:
        return {"Account": ACCOUNT, "Arn": f"arn:aws:sts::{ACCOUNT}:assumed-role/cloudpilot/x"}

    # ───────────── cost explorer
    def _ce__get_cost_and_usage(self, aws: FakeAWS, **kw: Any) -> dict[str, Any]:
        assert self._region == "us-east-1"
        period, [group] = kw["TimePeriod"], kw["GroupBy"]
        days: dict[str, list[dict[str, Any]]] = {}
        for (day, value), usd in aws.costs.items():
            if period["Start"] <= day < period["End"]:
                amount = {"Amount": str(usd), "Unit": "USD"}
                key = f"{group['Key']}${value}"
                days.setdefault(day, []).append(
                    {"Keys": [key], "Metrics": {"UnblendedCost": amount}}
                )
        found = [
            {"TimePeriod": {"Start": day}, "Groups": groups} for day, groups in sorted(days.items())
        ]
        # one day on each page
        at = int(kw.get("NextPageToken", 0))
        more = {"NextPageToken": str(at + 1)} if at + 1 < len(found) else {}
        return {"ResultsByTime": found[at : at + 1], **more}

    # ───────────── s3
    def _s3__head_bucket(self, aws: FakeAWS, Bucket: str) -> None:
        if not aws.bucket_ok:
            raise aws_error("404", "HeadBucket")

    def _s3__generate_presigned_url(
        self, aws: FakeAWS, operation: str, Params: dict[str, str], ExpiresIn: int
    ) -> str:
        assert operation == "put_object"
        return f"https://{Params['Bucket']}.s3.test/{Params['Key']}?signature=abc"

    def _s3__upload_file(
        self, aws: FakeAWS, path: str, bucket: str, key: str, ExtraArgs: dict[str, str]
    ) -> None:
        with open(path, "rb") as body:
            aws.objects[key] = body.read()

    def _s3__download_file(self, aws: FakeAWS, bucket: str, key: str, path: str) -> None:
        with open(path, "wb") as out:
            out.write(aws.objects[key])

    def _s3__get_object(self, aws: FakeAWS, Bucket: str, Key: str) -> dict[str, Any]:
        if Key not in aws.objects:
            raise aws_error("NoSuchKey", "GetObject")
        return {"Body": io.BytesIO(aws.objects[Key])}

    def _s3__list_objects_v2(self, aws: FakeAWS, Prefix: str, **_: Any) -> dict[str, Any]:
        return {"Contents": [{"Key": k} for k in sorted(aws.objects) if k.startswith(Prefix)]}

    def _s3__delete_objects(self, aws: FakeAWS, Bucket: str, Delete: dict[str, Any]) -> None:
        for item in Delete["Objects"]:
            aws.objects.pop(item["Key"], None)

    def _s3__delete_object(self, aws: FakeAWS, Bucket: str, Key: str) -> None:
        aws.objects.pop(Key, None)

    # ───────────── ecr
    def _ecr__describe_repositories(
        self, aws: FakeAWS, repositoryNames: list[str]
    ) -> dict[str, Any]:
        name = repositoryNames[0]
        if name not in aws.images:
            raise aws_error("RepositoryNotFoundException")
        return {"repositories": [{"repositoryUri": self._uri(name)}]}

    def _uri(self, name: str) -> str:
        return f"{ACCOUNT}.dkr.ecr.{self._session.region_name}.amazonaws.com/{name}"

    def _ecr__create_repository(self, aws: FakeAWS, **kw: Any) -> dict[str, Any]:
        aws.images[kw["repositoryName"]] = {}
        return {"repository": {"repositoryUri": self._uri(kw["repositoryName"])}}

    def _ecr__delete_repository(self, aws: FakeAWS, repositoryName: str, force: bool) -> None:
        if repositoryName not in aws.images:
            raise aws_error("RepositoryNotFoundException")
        assert force  # AWS refuses while there are images in it
        del aws.images[repositoryName]

    def _ecr__put_lifecycle_policy(self, aws: FakeAWS, **kw: Any) -> None:
        json.loads(kw["lifecyclePolicyText"])

    def _ecr__describe_images(
        self, aws: FakeAWS, repositoryName: str, imageIds: list[dict[str, str]]
    ) -> dict[str, Any]:
        if repositoryName not in aws.images:
            raise aws_error("RepositoryNotFoundException")
        digest = aws.images[repositoryName].get(imageIds[0]["imageTag"])
        if digest is None:
            raise aws_error("ImageNotFoundException")
        return {"imageDetails": [{"imageDigest": digest}]}

    # ───────────── codebuild
    def _codebuild__batch_get_projects(self, aws: FakeAWS, names: list[str]) -> dict[str, Any]:
        tags = [{"key": "cloudpilot:onboarding-version", "value": aws.onboarding_version}]
        return {"projects": [{"name": names[0], "tags": tags}]}

    def _codebuild__start_build(self, aws: FakeAWS, **kw: Any) -> dict[str, Any]:
        build_id = f"{kw['projectName']}:{aws.next_id()}"
        values = {v["name"]: v["value"] for v in kw["environmentVariablesOverride"]}
        aws.builds[build_id] = {"values": values, "polls": 0}
        return {"build": {"id": build_id}}

    def _codebuild__batch_get_builds(self, aws: FakeAWS, ids: list[str]) -> dict[str, Any]:
        return {"builds": [self._build_state(aws, build_id) for build_id in ids]}

    def _build_state(self, aws: FakeAWS, build_id: str) -> dict[str, Any]:
        build = aws.builds[build_id]
        build["polls"] += 1
        if build["polls"] == 1:
            return {"id": build_id, "buildStatus": "IN_PROGRESS", "currentPhase": "BUILD"}
        if aws.build_status == "SUCCEEDED":
            self._store_result(aws, build["values"])
        failed = [{"phaseType": aws.build_phase, "phaseStatus": "FAILED"}]
        return {
            "id": build_id,
            "buildStatus": aws.build_status,
            "currentPhase": "COMPLETED",
            "phases": [] if aws.build_status == "SUCCEEDED" else failed,
            "logs": {"groupName": "/cloudpilot/build", "streamName": "b"},
        }

    def _store_result(self, aws: FakeAWS, values: dict[str, str]) -> None:
        if "BUILD_SERVICES" in values:  # several images; the archive says their tags
            repository = values["REPOSITORY"].split("/", 1)[1]
            for tag in aws.tags_in_archive:
                aws.images[repository].setdefault(tag, "sha256:" + f"{aws.next_id():064x}")
            return
        repository, tag = values["IMAGE"].split("/", 1)[1].rsplit(":", 1)
        if values["OUTPUT"] == "image":
            aws.images[repository][tag] = "sha256:" + f"{aws.next_id():064x}"
            return
        folder, prefix = f"{aws.next_id():032x}", values["SITE_PREFIX"]
        aws.objects[f"{prefix}/{folder}/index.html"] = b"<html></html>"
        manifest = {"folder": folder, "files": 1, "bytes": 13, "spa": True}
        aws.objects[f"manifests/{prefix}/{tag}.json"] = json.dumps(manifest).encode()

    def _codebuild__stop_build(self, aws: FakeAWS, id: str) -> None: ...

    # ───────────── logs
    def _logs__get_log_events(self, aws: FakeAWS, **kw: Any) -> dict[str, Any]:
        return {"events": [{"message": f"a line of {kw['logStreamName']}\n"}]}

    def _logs__filter_log_events(self, aws: FakeAWS, **kw: Any) -> dict[str, Any]:
        """Oldest first and two lines a page, which is how the real one is awkward."""
        pattern = re.findall(r'(-?)("(?:[^"\\]|\\.)*")', kw.get("filterPattern", ""))
        found = [
            {"timestamp": int(at * 1000), "logStreamName": stream, "message": text}
            for at, stream, text in sorted(aws.said)
            if kw["startTime"] <= int(at * 1000) <= kw["endTime"]
            and stream.startswith(kw.get("logStreamNamePrefix", ""))
            and all((json.loads(words) in text) == (not minus) for minus, words in pattern)
        ]
        start = int(kw.get("nextToken", 0))
        more = {"nextToken": str(start + 2)} if len(found) > start + 2 else {}
        return {"events": found[start : start + 2], **more}

    def _cloudwatch__get_metric_data(self, aws: FakeAWS, **kw: Any) -> dict[str, Any]:
        def points(query: dict[str, Any]) -> list[tuple[datetime, float]]:
            return aws.numbers.get(query["MetricStat"]["Metric"]["MetricName"], [])

        return {
            "MetricDataResults": [
                {
                    "Id": query["Id"],
                    "Timestamps": [at for at, _ in points(query)],
                    "Values": [value for _, value in points(query)],
                }
                for query in kw["MetricDataQueries"]
            ]
        }

    def _logs__describe_log_groups(self, aws: FakeAWS, logGroupNamePrefix: str) -> dict[str, Any]:
        live = any(logGroupNamePrefix in arn for arn in aws.live)
        return {"logGroups": [{"logGroupName": logGroupNamePrefix}] if live else []}

    # ───────────── secrets manager
    def _secretsmanager__get_secret_value(self, aws: FakeAWS, SecretId: str) -> dict[str, Any]:
        secret = self._secret(aws, SecretId)
        return {"SecretString": secret["versions"][secret["current"]]}

    def _secret(self, aws: FakeAWS, name_or_arn: str) -> dict[str, Any]:
        for name, secret in aws.secrets.items():
            if name_or_arn in {name, secret["arn"]}:
                return secret
        raise aws_error("ResourceNotFoundException")

    def _secretsmanager__create_secret(self, aws: FakeAWS, **kw: Any) -> dict[str, str]:
        arn = f"arn:aws:secretsmanager:{REGION}:{ACCOUNT}:secret:{kw['Name']}-AbCdEf"
        version = f"v{aws.next_id()}"
        aws.secrets[kw["Name"]] = {
            "arn": arn,
            "current": version,
            "versions": {version: kw["SecretString"]},
            "labels": {"AWSCURRENT": version},
        }
        return {"ARN": arn, "VersionId": version}

    def _secretsmanager__put_secret_value(
        self, aws: FakeAWS, SecretId: str, SecretString: str
    ) -> dict[str, str]:
        secret = self._secret(aws, SecretId)
        version = f"v{aws.next_id()}"
        secret["versions"][version] = SecretString
        secret["labels"]["AWSPREVIOUS"] = secret["current"]
        secret["current"] = secret["labels"]["AWSCURRENT"] = version
        return {"ARN": secret["arn"], "VersionId": version}

    def _secretsmanager__list_secret_version_ids(self, aws: FakeAWS, **kw: Any) -> dict[str, Any]:
        secret = self._secret(aws, kw["SecretId"])
        return {"Versions": [{"VersionId": v} for v in secret["versions"]]}

    def _secretsmanager__describe_secret(self, aws: FakeAWS, SecretId: str) -> dict[str, Any]:
        stages: dict[str, list[str]] = {}
        for label, version in self._secret(aws, SecretId)["labels"].items():
            stages.setdefault(version, []).append(label)
        return {"VersionIdsToStages": stages}

    def _secretsmanager__update_secret_version_stage(self, aws: FakeAWS, **kw: Any) -> None:
        labels = self._secret(aws, kw["SecretId"])["labels"]
        assert labels.get(kw["VersionStage"]) == kw.get("RemoveFromVersionId")
        labels[kw["VersionStage"]] = kw["MoveToVersionId"]

    def _secretsmanager__delete_secret(self, aws: FakeAWS, **kw: Any) -> None:
        self._secret(aws, kw["SecretId"])
        aws.secrets.pop(kw["SecretId"])

    # ───────────── acm
    def _acm__request_certificate(self, aws: FakeAWS, **kw: Any) -> dict[str, str]:
        arn = f"arn:aws:acm:us-east-1:{ACCOUNT}:certificate/{aws.next_id()}"
        aws.certificates[arn] = {"name": kw["DomainName"], "Status": "PENDING_VALIDATION"}
        return {"CertificateArn": arn}

    def _acm__describe_certificate(self, aws: FakeAWS, CertificateArn: str) -> dict[str, Any]:
        certificate = aws.certificates[CertificateArn]
        name = certificate["name"]
        record = {"Name": f"_x.{name}.", "Type": "CNAME", "Value": "_y.acm-validations.aws."}
        options = [{"DomainName": name, "ResourceRecord": record}]
        return {
            "Certificate": {
                "Status": certificate["Status"],
                "DomainValidationOptions": options,
            }
        }

    def _acm__delete_certificate(self, aws: FakeAWS, CertificateArn: str) -> None:
        if aws.certificates.pop(CertificateArn, None) is None:
            raise aws_error("ResourceNotFoundException")

    # ───────────── ecs
    def _ecs__run_task(self, aws: FakeAWS, **kw: Any) -> dict[str, Any]:
        return {"tasks": [{"taskArn": "arn:aws:ecs:x:1:task/c/release-1"}]}

    def _ecs__describe_tasks(self, aws: FakeAWS, cluster: str, tasks: list[str]) -> dict[str, Any]:
        if tasks[0] in aws.live:
            return {"tasks": [{"taskArn": tasks[0], "lastStatus": "RUNNING"}]}
        container = {"name": "app", "exitCode": aws.command_exit}
        return {
            "tasks": [
                {
                    "taskArn": tasks[0],
                    "lastStatus": "STOPPED",
                    "containers": [container],
                    "stoppedReason": "Essential container in task exited",
                }
            ]
        }

    def _ecs__stop_task(self, aws: FakeAWS, **kw: Any) -> None: ...

    def _ecs__update_service(self, aws: FakeAWS, **kw: Any) -> dict[str, Any]:
        service = aws.service_named(kw["service"])
        if keeps := kw.get("deploymentConfiguration"):
            aws.keeps.setdefault(kw["service"], []).append(keeps["minimumHealthyPercent"])
        if "taskDefinition" not in kw:  # another number of copies, or how the next release goes
            service["desiredCount"] = kw.get("desiredCount", service["desiredCount"])
            return {"service": service}
        old = [{**d, "status": "ACTIVE"} for d in service["deployments"]]
        ours = {"id": f"ecs-{aws.next_id()}", "status": "PRIMARY", "rolloutState": "IN_PROGRESS"}
        service |= {
            "taskDefinition": kw["taskDefinition"],
            "desiredCount": kw["desiredCount"],
            "deployments": [ours, *old],
        }
        return {"service": service}

    def _ecs__describe_services(
        self, aws: FakeAWS, cluster: str, services: list[str]
    ) -> dict[str, Any]:
        if services[0].startswith("arn:"):  # the check after a destroy
            return {"services": [{"status": "ACTIVE" if services[0] in aws.live else "INACTIVE"}]}
        found = []
        for name in services:
            service = aws.service_named(name)
            newest = service["deployments"][0]
            if newest["rolloutState"] == "IN_PROGRESS":
                newest["rolloutState"] = "FAILED" if name in aws.unhealthy else aws.rollout
                service["runningCount"] = service["desiredCount"]
            if name not in aws.unhealthy:
                service["runningCount"] = service["desiredCount"]
            if name in aws.ends:
                newest["failedTasks"] = aws.ends[name]
            found.append(json.loads(json.dumps(service)))  # AWS answers with a copy
        return {"services": found}

    # ───────────── what sleeps outside of working hours
    def _application_autoscaling__register_scalable_target(self, aws: FakeAWS, **kw: Any) -> None:
        aws.suspended[kw["ResourceId"]] = all(kw["SuspendedState"].values())

    def _rds__describe_db_instances(self, aws: FakeAWS, **kw: Any) -> dict[str, Any]:
        state = aws.databases.get(kw["DBInstanceIdentifier"])
        if state is None:
            return self._exists(aws, **kw)
        return {"DBInstances": [{"DBInstanceStatus": state}]}

    def _rds__stop_db_instance(self, aws: FakeAWS, DBInstanceIdentifier: str) -> None:
        if aws.databases[DBInstanceIdentifier] != "available":
            raise aws_error("InvalidDBInstanceState")
        aws.databases[DBInstanceIdentifier] = "stopping"

    def _rds__start_db_instance(self, aws: FakeAWS, DBInstanceIdentifier: str) -> None:
        if aws.databases[DBInstanceIdentifier] != "stopped":
            raise aws_error("InvalidDBInstanceState")
        aws.databases[DBInstanceIdentifier] = "starting"

    def _ecs__describe_clusters(self, aws: FakeAWS, clusters: list[str]) -> dict[str, Any]:
        return {"clusters": [{"status": "ACTIVE" if clusters[0] in aws.live else "INACTIVE"}]}

    def _ecs__list_tasks(self, aws: FakeAWS, **kw: Any) -> dict[str, Any]:
        return {"taskArns": ["arn:aws:ecs:x:1:task/c/app-9"]}

    def _ecs__describe_task_definition(self, aws: FakeAWS, taskDefinition: str) -> dict[str, Any]:
        live = taskDefinition in aws.live
        return {"taskDefinition": {"status": "INACTIVE" if live else "DELETE_IN_PROGRESS"}}

    def _ecs__list_task_definition_families(self, aws: FakeAWS, **kw: Any) -> dict[str, Any]:
        return {"families": [f"{kw['familyPrefix']}app"]}

    def _ecs__list_task_definitions(
        self, aws: FakeAWS, familyPrefix: str, status: str
    ) -> dict[str, Any]:
        return {"taskDefinitionArns": ["arn:td:1"] if status == "INACTIVE" else []}

    def _ecs__deregister_task_definition(self, aws: FakeAWS, taskDefinition: str) -> None:
        raise aws_error("ClientException")  # already inactive

    def _ecs__delete_task_definitions(self, aws: FakeAWS, taskDefinitions: list[str]) -> None: ...

    # ───────────── tagging
    def _resourcegroupstaggingapi__get_resources(self, aws: FakeAWS, **kw: Any) -> dict[str, Any]:
        mine = [a for a in aws.tagged if (a.split(":")[3] or "us-east-1") == self._region]
        index = int(kw.get("PaginationToken") or 0)
        page: dict[str, Any] = {
            "ResourceTagMappingList": [{"ResourceARN": a} for a in mine[index : index + 2]]
        }
        if index + 2 < len(mine):
            page["PaginationToken"] = str(index + 2)
        return page
