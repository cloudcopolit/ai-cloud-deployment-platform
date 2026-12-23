"""What each staff role may do. There is no permission to read a secret, a customer's source or
logs, to approve a plan, or to change an environment: nobody here can (ADR-057)."""

from typing import Literal

from app.core.errors import Forbidden
from app.models import StaffUser

StaffRole = Literal["SUPPORT", "BILLING", "ENGINEER", "SUPERADMIN"]
StaffPermission = Literal[
    "customers",  # teams, their people, plans and connections
    "limits",  # another limit than the plan's, for a while
    "pause",  # stop new work of a team
    "billing",  # prices, invoices, credit, refunds
    "work",  # analyses, deployments, deliveries, servers
    "work.act",  # stop one, or have it tried again
    "platform",  # numbers, use of language models
    "switches",  # turn a part of CloudPilot off
    "staff",  # who is staff, and what staff did
]

ROLES: dict[str, frozenset[StaffPermission]] = {
    "SUPPORT": frozenset({"customers", "work", "work.act", "platform"}),
    "BILLING": frozenset({"customers", "limits", "billing", "platform"}),
    "ENGINEER": frozenset({"customers", "work", "work.act", "platform", "switches"}),
    "SUPERADMIN": frozenset(
        {
            "customers",
            "limits",
            "pause",
            "billing",
            "work",
            "work.act",
            "platform",
            "switches",
            "staff",
        }
    ),
}


def require(staff: StaffUser, permission: StaffPermission) -> None:
    if permission not in ROLES.get(staff.role, frozenset()):
        raise Forbidden(
            f"Your role ({staff.role.lower()}) may not do this.", details={"permission": permission}
        )
