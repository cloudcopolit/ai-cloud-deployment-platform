import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.client import of_a_client

ROLES = ("OWNER", "ADMIN", "DEVELOPER", "APPROVER", "BILLING", "VIEWER")
ROLES_SQL = ",".join(f"'{role}'" for role in ROLES)
# the others are about the whole team
CLIENT_ROLES = ("DEVELOPER", "APPROVER", "VIEWER")
FOR_ONE_CLIENT = "client_id IS NULL OR role IN ({})".format(
    ",".join(f"'{role}'" for role in CLIENT_ROLES)
)


class TeamMember(Base):
    """Junction table between users and teams (N:M)."""

    __tablename__ = "team_members"
    __table_args__ = (
        CheckConstraint(f"role IN ({ROLES_SQL})", name="role_valid"),
        CheckConstraint(FOR_ONE_CLIENT, name="one_client"),
        of_a_client("team_members"),
    )

    team_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("teams.id", ondelete="RESTRICT"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True, index=True
    )
    role: Mapped[str] = mapped_column(String(20), default="DEVELOPER")
    # sees and does nothing outside of this client's projects
    client_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
