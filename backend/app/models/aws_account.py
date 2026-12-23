import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.client import of_a_client
from app.models.type import UUIDPrimaryKeyMixin


class AWSAccount(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "aws_accounts"
    __table_args__ = (
        of_a_client("aws_accounts"),
        CheckConstraint(
            "status IN ('PENDING_VERIFICATION','ACTIVE','VERIFICATION_FAILED','DISCONNECTED')",
            name="ck_aws_accounts_status",
        ),
    )

    team_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), index=True
    )
    # only this client's projects may run here
    client_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    aws_account_id: Mapped[str] = mapped_column(String(12))
    role_arn: Mapped[str | None] = mapped_column(Text)
    readonly_role_arn: Mapped[str | None] = mapped_column(Text)
    external_id: Mapped[str] = mapped_column(String(64), unique=True)
    default_region: Mapped[str] = mapped_column(String(32), default="us-east-1")
    status: Mapped[str] = mapped_column(String(24), default="PENDING_VERIFICATION")
    connected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # onboarding (ADR-027) and the last verification's evidence (ADR-028)
    state_bucket: Mapped[str | None] = mapped_column(String(63))
    boundary_arn: Mapped[str | None] = mapped_column(Text)
    onboarding_stack: Mapped[str | None] = mapped_column(String(128))
    verified_identity_arn: Mapped[str | None] = mapped_column(Text)
    external_id_enforced: Mapped[bool | None] = mapped_column(Boolean)
    verification_message: Mapped[str | None] = mapped_column(Text)
    # version of the onboarding stack found in the customer's account at the last verification
    onboarding_version: Mapped[int | None] = mapped_column(Integer)
    # read once a day what our resources really cost there; every read costs the customer a cent
    reads_costs: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    costs_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    costs_error: Mapped[str | None] = mapped_column(String(300))  # why it did not work
