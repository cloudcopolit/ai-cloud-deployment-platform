"""Certificates for the customer's own domains. CloudFront reads them from us-east-1 whatever the
region of the application, and AWS renews them for free while the DNS record stays."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from botocore.exceptions import ClientError

from app.deploy.aws import client

CERTIFICATE_REGION = "us-east-1"
_STATUS = {"PENDING_VALIDATION": "PENDING_VALIDATION", "ISSUED": "ISSUED"}


@dataclass(frozen=True)
class Certificate:
    arn: str
    status: str  # PENDING_VALIDATION | ISSUED | FAILED
    records: list[dict[str, str]]


def request(session: Any, name: str, *, token: str, tags: dict[str, str]) -> Certificate:
    """Ask for a certificate. The same token within an hour returns the same certificate."""
    arn = client(session, "acm", CERTIFICATE_REGION).request_certificate(
        DomainName=name,
        ValidationMethod="DNS",
        IdempotencyToken=token[:32],
        Tags=[{"Key": k, "Value": v} for k, v in tags.items()],
    )["CertificateArn"]
    return describe(session, arn)


def describe(session: Any, arn: str) -> Certificate:
    """Status and the DNS record that proves ownership (AWS publishes it after a few seconds)."""
    certificate = client(session, "acm", CERTIFICATE_REGION).describe_certificate(
        CertificateArn=arn
    )["Certificate"]
    records = [
        {"name": r["Name"].rstrip("."), "type": r["Type"], "value": r["Value"].rstrip(".")}
        for option in certificate.get("DomainValidationOptions", [])
        if (r := option.get("ResourceRecord"))
    ]
    return Certificate(arn, _STATUS.get(certificate["Status"], "FAILED"), records)


def delete(session: Any, arn: str) -> None:
    try:
        client(session, "acm", CERTIFICATE_REGION).delete_certificate(CertificateArn=arn)
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ResourceNotFoundException":
            raise
