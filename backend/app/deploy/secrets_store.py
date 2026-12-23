"""An environment's secret values, kept only in AWS Secrets Manager in the customer's account: one
secret per environment holding a JSON object, one key per variable. CloudPilot stores the names,
the ARN and the version; values pass through memory on their way in and are never read back out to
anyone (ADR-038)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from botocore.exceptions import ClientError

from app.deploy.aws import client

LIVE, PREVIOUS = "cloudpilot-live", "cloudpilot-previous"
MAX_BYTES = 60_000  # Secrets Manager's own limit is 64 KiB


class SecretTooLarge(ValueError):
    """The environment's secrets together exceed what one Secrets Manager secret can hold."""


@dataclass(frozen=True)
class SecretVersion:
    arn: str
    version_id: str


def secret_name(environment_id: str) -> str:
    return f"cloudpilot/{environment_id}/app"


def write(
    session: Any, *, environment_id: str, changes: Mapping[str, str | None], tags: Mapping[str, str]
) -> SecretVersion:
    """Create or update the secret. ``None`` removes a key. Returns the new version."""
    manager = client(session, "secretsmanager")
    name = secret_name(environment_id)
    try:
        current = json.loads(manager.get_secret_value(SecretId=name)["SecretString"])
        exists = True
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ResourceNotFoundException":
            raise
        current, exists = {}, False
    values = {**current, **{k: v for k, v in changes.items() if v is not None}}
    for key, value in changes.items():
        if value is None:
            values.pop(key, None)
    text = json.dumps(values, sort_keys=True)
    if len(text.encode()) > MAX_BYTES:
        raise SecretTooLarge("The secrets of one environment can hold 60 KB in total.")
    if exists:
        saved = manager.put_secret_value(SecretId=name, SecretString=text)
    else:
        saved = manager.create_secret(
            Name=name,
            Description="Variables of a CloudPilot environment",
            SecretString=text,
            Tags=[{"Key": k, "Value": v} for k, v in tags.items()],
        )
    return SecretVersion(saved["ARN"], saved["VersionId"])


def version_exists(session: Any, arn: str, version_id: str) -> bool:
    """Secrets Manager removes versions that no release uses any more."""
    manager = client(session, "secretsmanager")
    try:
        versions = manager.list_secret_version_ids(
            SecretId=arn, IncludeDeprecated=True, MaxResults=100
        )["Versions"]
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ResourceNotFoundException":
            return False
        raise
    return any(v["VersionId"] == version_id for v in versions)


def keep_version(session: Any, arn: str, version_id: str) -> None:
    """Label the version a release uses, and the one before it. Secrets Manager deletes versions
    without a label, and a task that restarts later still needs its own."""
    manager = client(session, "secretsmanager")
    stages: dict[str, list[str]] = manager.describe_secret(SecretId=arn).get(
        "VersionIdsToStages", {}
    )
    holder = {label: version for version, labels in stages.items() for label in labels}
    live = holder.get(LIVE)
    if live == version_id:
        return
    if live:
        _move(manager, arn, PREVIOUS, to=live, held_by=holder.get(PREVIOUS))
    _move(manager, arn, LIVE, to=version_id, held_by=live)


def _move(manager: Any, arn: str, label: str, *, to: str, held_by: str | None) -> None:
    if held_by == to:
        return
    extra = {"RemoveFromVersionId": held_by} if held_by else {}
    manager.update_secret_version_stage(
        SecretId=arn, VersionStage=label, MoveToVersionId=to, **extra
    )


def delete(session: Any, environment_id: str) -> None:
    try:
        client(session, "secretsmanager").delete_secret(
            SecretId=secret_name(environment_id), ForceDeleteWithoutRecovery=True
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ResourceNotFoundException":
            raise
