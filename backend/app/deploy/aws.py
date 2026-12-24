"""AWS sessions (ADR-028): CloudPilot's own identity comes only from CLOUDPILOT_AWS_*; customer
access is always STS AssumeRole with the account's External ID, for one job at a time.
Credentials are never logged, stored or returned by the API."""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import boto3
from botocore.config import Config
from botocore.credentials import RefreshableCredentials
from botocore.exceptions import BotoCoreError, ClientError
from botocore.session import get_session

from app.core.config import settings
from app.deploy import onboarding

logger = logging.getLogger("cloudpilot.deploy")

# ignore_configured_endpoint_urls: the containers' AWS_ENDPOINT_URL points at LocalStack and
# boto3 would otherwise send CloudPilot's real identity there (ADR-028)
_BOTO = Config(
    retries={"max_attempts": 5, "mode": "standard"},
    connect_timeout=10,
    read_timeout=60,
    ignore_configured_endpoint_urls=True,
)


RENEW_BEFORE = timedelta(minutes=15)  # what is left when new credentials are taken


class DeployUnavailable(RuntimeError):
    """CloudPilot has no AWS identity configured: deployments are disabled."""


@dataclass(frozen=True)
class TempCredentials:
    access_key_id: str
    secret_access_key: str
    session_token: str
    expiration: datetime
    session_name: str

    def __repr__(self) -> str:  # never print the secret parts
        return f"TempCredentials(session_name={self.session_name!r}, expiration={self.expiration})"


def _has_keys() -> bool:
    return bool(settings.cloudpilot_aws_access_key_id and settings.cloudpilot_aws_secret_access_key)


def deploy_enabled() -> bool:
    return _has_keys() or bool(settings.cloudpilot_aws_role_arn)


def _credentials(answer: Mapping[str, Any], session_name: str) -> TempCredentials:
    creds = answer["Credentials"]
    return TempCredentials(
        access_key_id=creds["AccessKeyId"],
        secret_access_key=creds["SecretAccessKey"],
        session_token=creds["SessionToken"],
        expiration=creds["Expiration"],
        session_name=session_name,
    )


_own_role: TempCredentials | None = None
_own_role_lock = threading.Lock()


def _role_session(role_arn: str) -> boto3.session.Session:
    """The role customers trust, taken with the identity AWS gives this process. Kept until
    shortly before it ends."""
    global _own_role
    with _own_role_lock:
        if _own_role is None or _own_role.expiration - datetime.now(UTC) < RENEW_BEFORE:
            mine = boto3.session.Session(region_name=settings.cloudpilot_aws_region)
            answer = client(mine, "sts").assume_role(
                RoleArn=role_arn, RoleSessionName="cloudpilot", DurationSeconds=3600
            )
            _own_role = _credentials(answer, "cloudpilot")
        taken = _own_role
    return session_for(taken, settings.cloudpilot_aws_region)


def platform_session() -> boto3.session.Session:
    if not deploy_enabled():
        raise DeployUnavailable("CloudPilot's AWS identity (CLOUDPILOT_AWS_*) is not configured.")
    if not _has_keys():
        return _role_session(str(settings.cloudpilot_aws_role_arn))
    return boto3.session.Session(
        aws_access_key_id=settings.cloudpilot_aws_access_key_id,
        aws_secret_access_key=settings.cloudpilot_aws_secret_access_key,
        region_name=settings.cloudpilot_aws_region,
    )


def own_session() -> boto3.session.Session:
    """This process as itself, for what is in our own account: with the keys it was given, or
    with the identity it has where it runs. Never for a customer's account."""
    if _has_keys():
        return platform_session()
    return boto3.session.Session(region_name=settings.cloudpilot_aws_region)


def client(session: boto3.session.Session, service: str, region: str | None = None) -> Any:
    return session.client(
        service,
        region_name=region or session.region_name,
        endpoint_url=settings.cloudpilot_aws_endpoint_url or None,
        config=_BOTO,
    )


def upload_url(session: boto3.session.Session, bucket: str, key: str, expires_s: int) -> str:
    """Address that accepts one file and nothing else, for a process without credentials.

    Signed for the bucket's own region. By default it names the host for all regions, which sends
    everybody on for a bucket that is young, and the signature does not hold at the other host."""
    endpoint = settings.cloudpilot_aws_endpoint_url or None
    regional = Config(s3={"addressing_style": "virtual"}) if endpoint is None else Config()
    s3 = session.client(
        "s3",
        region_name=session.region_name,
        endpoint_url=endpoint,
        config=_BOTO.merge(Config(signature_version="s3v4")).merge(regional),
    )
    return str(
        s3.generate_presigned_url(
            "put_object", Params={"Bucket": bucket, "Key": key}, ExpiresIn=expires_s
        )
    )


def platform_principal_arn() -> str:
    """The ARN customers trust in the onboarding template."""
    if not _has_keys() and settings.cloudpilot_aws_role_arn:
        return settings.cloudpilot_aws_role_arn
    identity = client(platform_session(), "sts").get_caller_identity()
    return str(identity["Arn"])


def assume(
    role_arn: str,
    *,
    external_id: str | None,
    session_name: str,
    duration_s: int = 3600,
    policy: dict[str, Any] | None = None,
) -> TempCredentials:
    """``policy`` narrows the session below what the role allows, for single-purpose calls."""
    kwargs: dict[str, object] = {
        "RoleArn": role_arn,
        "RoleSessionName": session_name[:64],
        "DurationSeconds": duration_s,
    }
    if external_id is not None:
        kwargs["ExternalId"] = external_id
    if policy is not None:
        kwargs["Policy"] = json.dumps(policy, separators=(",", ":"))
    answer = client(platform_session(), "sts").assume_role(**kwargs)
    return _credentials(answer, session_name[:64])


class JobAccess:
    """The customer's role for one job, renewed for as long as the job takes. When CloudPilot
    itself works with a role, AWS ends the next role's session after an hour, and a first apply
    that creates a database and a distribution can take longer."""

    def __init__(self, take: Callable[[], TempCredentials]) -> None:
        self._take, self._lock = take, threading.Lock()
        self._taken = take()

    @property
    def session_name(self) -> str:
        return self._taken.session_name

    def current(self) -> TempCredentials:
        with self._lock:
            if self._taken.expiration - datetime.now(UTC) < RENEW_BEFORE:
                self._taken = self._take()
            return self._taken

    @contextmanager
    def kept_in(self, path: Path, *, every_s: float = 60) -> Iterator[None]:
        """A file that always holds valid credentials, for another program to read. That program
        never learns how they are renewed."""
        done = threading.Event()

        def write() -> None:
            creds = self.current()
            fresh = path.with_suffix(".new")
            fresh.touch(mode=0o600)
            fresh.write_text(json.dumps(_for_another_program(creds)), encoding="utf-8")
            fresh.replace(path)

        def keep() -> None:
            while not done.wait(every_s):
                try:
                    write()
                except (BotoCoreError, ClientError) as exc:  # tried again long before they end
                    logger.warning("the session of a job was not renewed: %s", type(exc).__name__)

        write()
        thread = threading.Thread(target=keep, daemon=True)
        thread.start()
        try:
            yield
        finally:
            done.set()
            thread.join(timeout=30)
            path.unlink(missing_ok=True)


def _for_another_program(creds: TempCredentials) -> dict[str, Any]:
    """What AWS's libraries expect from a ``credential_process``. They ask again at the time
    given here, which is well before the end."""
    return {
        "Version": 1,
        "AccessKeyId": creds.access_key_id,
        "SecretAccessKey": creds.secret_access_key,
        "SessionToken": creds.session_token,
        "Expiration": (creds.expiration - RENEW_BEFORE / 2).isoformat(),
    }


def session_for(creds: TempCredentials | JobAccess, region: str) -> boto3.session.Session:
    if isinstance(creds, JobAccess):
        return _renewed_session(creds, region)
    return boto3.session.Session(
        aws_access_key_id=creds.access_key_id,
        aws_secret_access_key=creds.secret_access_key,
        aws_session_token=creds.session_token,
        region_name=region,
    )


def _renewed_session(access: JobAccess, region: str) -> boto3.session.Session:
    def ask() -> dict[str, str]:
        creds = access.current()
        return {
            "access_key": creds.access_key_id,
            "secret_key": creds.secret_access_key,
            "token": creds.session_token,
            "expiry_time": creds.expiration.isoformat(),
        }

    core = get_session()
    core._credentials = RefreshableCredentials.create_from_metadata(  # the only place to put them
        metadata=ask(), refresh_using=ask, method="cloudpilot"
    )
    return boto3.session.Session(botocore_session=core, region_name=region)


def narrow(actions: list[str], resources: list[str]) -> dict[str, Any]:
    """Session policy for one purpose."""
    return {
        "Version": "2012-10-17",
        "Statement": [{"Effect": "Allow", "Action": actions, "Resource": resources}],
    }


@dataclass(frozen=True)
class Verification:
    ok: bool
    identity_arn: str | None
    external_id_enforced: bool | None
    state_bucket_ok: bool | None
    message: str
    onboarding_version: int | None = None


def verify_account(
    *,
    account_id: str,
    role_arn: str,
    external_id: str,
    state_bucket: str,
    region: str,
    session_name: str,
    build_project: str,
) -> Verification:
    """Real STS AssumeRole with the External ID; then prove the External ID is required and
    the state bucket is reachable with the assumed role."""
    try:
        creds = assume(role_arn, external_id=external_id, session_name=session_name, duration_s=900)
    except (ClientError, BotoCoreError) as exc:
        code = exc.response["Error"]["Code"] if isinstance(exc, ClientError) else type(exc).__name__
        return Verification(
            False, None, None, None, f"AssumeRole with the External ID failed ({code})."
        )
    session = session_for(creds, region)
    identity = client(session, "sts").get_caller_identity()
    if identity["Account"] != account_id:
        return Verification(
            False,
            identity["Arn"],
            None,
            None,
            f"The role belongs to account {identity['Account']}, not {account_id}.",
        )
    try:
        assume(role_arn, external_id=None, session_name=f"{session_name}-noext", duration_s=900)
        enforced = False
    except ClientError as exc:
        enforced = exc.response["Error"]["Code"] in {"AccessDenied", "AccessDeniedException"}
    try:
        client(session, "s3").head_bucket(Bucket=state_bucket)
        bucket_ok = True
    except ClientError:
        bucket_ok = False
    if not enforced:
        return Verification(
            False,
            identity["Arn"],
            False,
            bucket_ok,
            "The role can be assumed WITHOUT the External ID; redeploy the onboarding template.",
        )
    if not bucket_ok:
        return Verification(
            False,
            identity["Arn"],
            True,
            False,
            f"The state bucket {state_bucket} is not reachable with the role.",
        )
    version = _onboarding_version(session, build_project)
    if version < onboarding.VERSION:
        return Verification(
            False,
            identity["Arn"],
            True,
            True,
            "The CloudPilot stack in this account is an older version: open the setup page and "
            "update it, then verify again.",
            version,
        )
    return Verification(True, identity["Arn"], True, True, "Verified.", version)


def _onboarding_version(session: boto3.session.Session, build_project: str) -> int:
    """Version tag of the build project; the first version of the stack had none."""
    try:
        found = client(session, "codebuild").batch_get_projects(names=[build_project])["projects"]
    except ClientError:
        return 1
    tags = {t["key"]: t["value"] for p in found for t in p.get("tags", [])}
    return int(tags.get(onboarding.VERSION_TAG, "1"))
