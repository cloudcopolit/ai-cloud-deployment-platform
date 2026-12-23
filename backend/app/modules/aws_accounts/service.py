"""Connecting a customer's AWS account: names, the onboarding stack, and proof that the role works
only with its External ID (ADR-027/028)."""

from __future__ import annotations

import secrets
import threading
import time
import uuid
from datetime import UTC, datetime

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import settings
from app.core.errors import NotFound
from app.core.permissions import Permission, require
from app.core.ratelimit import limit_team
from app.deploy import aws, network
from app.deploy.onboarding import (
    OnboardingNames,
    parameters,
    quick_create_url,
    render_template,
)
from app.models import AWSAccount, User
from app.modules.aws_accounts.access import require_deploy
from app.modules.aws_accounts.schemas import (
    AWSAccountConnectRequest,
    AWSAccountRead,
    AWSAccountUpdate,
    EgressIpRead,
    OnboardingRead,
)
from app.modules.clients.lookup import client_of, give_place


def _names(account: AWSAccount) -> OnboardingNames:
    return OnboardingNames(account_id=account.aws_account_id, suffix=account.id.hex[:8])


def connect_aws_account(
    db: Session,
    team_id: uuid.UUID,
    user: User,
    data: AWSAccountConnectRequest,
    request: Request | None = None,
) -> AWSAccountRead:
    require(db, user, team_id, "connections")
    client = client_of(db, team_id, data.client_id) if data.client_id else None
    account = AWSAccount(
        id=uuid.uuid4(),
        team_id=team_id,
        client_id=client.id if client else None,
        aws_account_id=data.aws_account_id,
        # unique per account, >= 32 chars (ADR-027); an identifier, not a secret
        external_id=f"cp-{secrets.token_hex(20)}",
        default_region=data.default_region,
        status="PENDING_VERIFICATION",
    )
    names = _names(account)
    account.role_arn = names.role_arn
    account.state_bucket = names.state_bucket
    account.boundary_arn = names.boundary_arn
    account.onboarding_stack = names.stack_name
    db.add(account)
    db.flush()
    audit.record(
        db,
        team_id=team_id,
        action="AWS_ACCOUNT_CONNECTED",
        target_type="aws_account",
        target_id=account.id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={"aws_account_id": account.aws_account_id, "region": account.default_region},
    )
    db.commit()
    db.refresh(account)
    return AWSAccountRead.model_validate(account)


def update_aws_account(
    db: Session,
    account_id: uuid.UUID,
    user: User,
    data: AWSAccountUpdate,
    request: Request | None = None,
) -> AWSAccountRead:
    account = _account_for(db, account_id, user, "connections")
    if data.client_id != account.client_id:
        give_place(db, account, data.client_id, user, request)
        db.commit()
    return AWSAccountRead.model_validate(account)


def list_team_aws_accounts(db: Session, team_id: uuid.UUID, user: User) -> list[AWSAccountRead]:
    require(db, user, team_id, "team")
    rows = db.scalars(
        select(AWSAccount)
        .where(AWSAccount.team_id == team_id)
        .order_by(AWSAccount.connected_at.desc())
    ).all()
    return [AWSAccountRead.model_validate(r) for r in rows]


def _account_for(
    db: Session, account_id: uuid.UUID, user: User, permission: Permission = "team"
) -> AWSAccount:
    account = db.get(AWSAccount, account_id)
    if account is None:
        raise NotFound("AWS account not found.")
    require(db, user, account.team_id, permission)
    return account


_principal_cache: tuple[float, str] | None = None
_principal_lock = threading.Lock()


def _platform_principal() -> str:
    global _principal_cache
    with _principal_lock:
        if _principal_cache and time.monotonic() - _principal_cache[0] < 600:
            return _principal_cache[1]
        arn = aws.platform_principal_arn()
        _principal_cache = (time.monotonic(), arn)
        return arn


def onboarding(db: Session, account_id: uuid.UUID, user: User) -> OnboardingRead:
    account = _account_for(db, account_id, user, "connections")
    require_deploy()
    names = _names(account)
    principal = _platform_principal()
    return OnboardingRead(
        stack_name=names.stack_name,
        region=account.default_region,
        role_arn=names.role_arn,
        state_bucket=names.state_bucket,
        boundary_arn=names.boundary_arn,
        external_id=account.external_id,
        platform_principal_arn=principal,
        template=render_template(),
        cli_command=(
            f"aws cloudformation deploy --region {account.default_region} --stack-name "
            f"{names.stack_name} --template-file cloudpilot-onboarding.json "
            "--capabilities CAPABILITY_NAMED_IAM --parameter-overrides "
            + " ".join(
                f"{k}={v}" for k, v in parameters(names, account.external_id, principal).items()
            )
        ),
        quick_create_url=quick_create_url(
            names,
            external_id=account.external_id,
            principal=principal,
            region=account.default_region,
            template_url=settings.onboarding_template_url,
        ),
    )


def verify_aws_account(
    db: Session, account_id: uuid.UUID, user: User, request: Request | None = None
) -> AWSAccountRead:
    account = _account_for(db, account_id, user, "connections")
    require_deploy()
    limit_team(db, account.team_id, "aws_verify")
    session_name = f"cp-verify-{account.id.hex[:8]}-{int(time.time())}"
    result = aws.verify_account(
        account_id=account.aws_account_id,
        role_arn=account.role_arn or "",
        external_id=account.external_id,
        state_bucket=account.state_bucket or "",
        region=account.default_region,
        session_name=session_name,
        build_project=_names(account).build_project,
    )
    account.onboarding_version = result.onboarding_version
    account.status = "ACTIVE" if result.ok else "VERIFICATION_FAILED"
    account.verified_identity_arn = result.identity_arn
    account.external_id_enforced = result.external_id_enforced
    account.verification_message = result.message
    if result.ok:
        account.last_verified_at = datetime.now(UTC)
    audit.record(
        db,
        team_id=account.team_id,
        action="AWS_ACCOUNT_VERIFIED" if result.ok else "AWS_ACCOUNT_VERIFICATION_FAILED",
        target_type="aws_account",
        target_id=account.id,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details={
            "session_name": session_name,
            "identity_arn": result.identity_arn,
            "external_id_enforced": result.external_id_enforced,
            "state_bucket_ok": result.state_bucket_ok,
            "message": result.message,
            "onboarding_version": result.onboarding_version,
        },
    )
    db.commit()
    db.refresh(account)
    return AWSAccountRead.model_validate(account)


def egress_ip() -> EgressIpRead:
    """The address CloudPilot's own checks come from."""
    ip = network.detected_ip()
    return EgressIpRead(ip=ip, cidr=f"{ip}/32", source="checkip.amazonaws.com")
