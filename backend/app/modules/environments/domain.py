"""The customer's own address for an environment."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound, UpstreamError
from app.core.ratelimit import limit_team
from app.deploy import domains
from app.models import Environment, EnvironmentDomain, Server, User
from app.modules.aws_accounts.access import customer_session
from app.modules.environments.lookup import (
    account_of,
    domain_of,
    environment_for,
    environment_tags,
    live_deployment,
    not_a_copy,
    record,
    server_of,
)
from app.modules.environments.schemas import DnsRecord, DomainRead, DomainRequest
from app.servers import names


def _on_server(db: Session, row: EnvironmentDomain, server: Server) -> DomainRead:
    """The proxy on the server gets the certificate by itself, once the name leads there."""
    address = server.public_address
    if row.status != "ISSUED" and address and names.leads_to(row.name, address):
        row.status = "ISSUED"
        db.commit()
    kind: Literal["A", "AAAA"] = "AAAA" if ":" in (address or "") else "A"
    records = (
        [DnsRecord(purpose="traffic", name=row.name, type=kind, value=address)] if address else []
    )
    return DomainRead(name=row.name, status=row.status, records=records)


def _add_on_server(
    db: Session, environment: Environment, server: Server, name: str
) -> EnvironmentDomain:
    taken = db.scalar(
        select(EnvironmentDomain.id)
        .join(Environment, Environment.id == EnvironmentDomain.environment_id)
        .where(Environment.server_id == server.id, EnvironmentDomain.name == name)
    )
    if taken is not None:
        raise Conflict(f"Another environment on this server already answers to {name}.")
    row = EnvironmentDomain(environment_id=environment.id, name=name, status="PENDING_VALIDATION")
    db.add(row)
    return row


def _domain_read(db: Session, row: EnvironmentDomain) -> DomainRead:
    records = [
        DnsRecord(purpose="certificate", name=r["name"], value=r["value"])
        for r in row.validation_records
    ]
    live = live_deployment(db, row.environment_id)
    target = (live.outputs or {}).get("cloudfront_domain") if live else None
    if target:
        records.append(DnsRecord(purpose="traffic", name=row.name, value=target))
    return DomainRead(name=row.name, status=row.status, records=records)


def _certificate_session(db: Session, environment: Environment) -> Any:
    return customer_session(
        account_of(db, environment),
        purpose="domain",
        actions=[
            "acm:RequestCertificate",
            "acm:DescribeCertificate",
            "acm:DeleteCertificate",
            "acm:AddTagsToCertificate",
        ],
        resources=["*"],
    )


def set_domain(
    db: Session,
    environment_id: uuid.UUID,
    user: User,
    data: DomainRequest,
    request: Request | None = None,
) -> DomainRead:
    environment, project = environment_for(db, environment_id, user, "environments")
    not_a_copy(environment)
    if domain_of(db, environment.id) is not None:
        raise Conflict("Remove the current domain first.")
    limit_team(db, project.team_id, "domain")
    if server := server_of(db, environment):
        row = _add_on_server(db, environment, server, data.name)
        record(db, project, environment, user, request, "DOMAIN_ADDED", {"domain": data.name})
        db.commit()
        return _on_server(db, row, server)
    session = _certificate_session(db, environment)
    try:
        certificate = domains.request(
            session, data.name, token=environment.id.hex, tags=environment_tags(environment)
        )
    except (ClientError, BotoCoreError) as exc:
        raise UpstreamError("AWS did not accept the certificate request.") from exc
    row = EnvironmentDomain(
        environment_id=environment.id,
        name=data.name,
        certificate_arn=certificate.arn,
        status=certificate.status,
        validation_records=certificate.records,
    )
    db.add(row)
    record(db, project, environment, user, request, "DOMAIN_ADDED", {"domain": data.name})
    db.commit()
    return _domain_read(db, row)


def read_domain(db: Session, environment_id: uuid.UUID, user: User) -> DomainRead | None:
    """Current state; asks AWS while the certificate is waiting for the DNS record."""
    environment, _ = environment_for(db, environment_id, user)
    row = domain_of(db, environment.id)
    if row is None:
        return None
    if server := server_of(db, environment):
        return _on_server(db, row, server)
    if row.status != "ISSUED" or not row.validation_records:
        try:
            current = domains.describe(
                _certificate_session(db, environment), row.certificate_arn or ""
            )
        except (ClientError, BotoCoreError) as exc:
            raise UpstreamError("AWS did not answer about the certificate.") from exc
        row.status, row.validation_records = current.status, current.records
        db.commit()
    return _domain_read(db, row)


def remove_domain(
    db: Session, environment_id: uuid.UUID, user: User, request: Request | None = None
) -> None:
    environment, project = environment_for(db, environment_id, user, "environments")
    row = domain_of(db, environment.id)
    if row is None:
        raise NotFound("This environment has no domain.")
    if row.certificate_arn:
        try:
            domains.delete(_certificate_session(db, environment), row.certificate_arn)
        except ClientError as exc:
            # still attached until the next deployment; an unused certificate costs nothing
            if exc.response["Error"]["Code"] != "ResourceInUseException":
                raise UpstreamError("AWS did not delete the certificate.") from exc
    db.delete(row)
    record(db, project, environment, user, request, "DOMAIN_REMOVED", {"domain": row.name})
    db.commit()
