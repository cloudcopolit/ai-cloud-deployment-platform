"""What CloudPilot can deploy by itself today. One place, so the analysis never promises more than
the architecture and the deployment deliver."""

from __future__ import annotations

# Data store found in the repository -> managed engine CloudPilot creates.
MANAGED_DATABASES = {"postgresql": "postgres", "mysql": "mysql"}
# Need no resource of their own: a file the customer chose to keep, or a bucket named by the app.
NO_RESOURCE_NEEDED = frozenset({"sqlite", "s3"})


def not_automated(engines: set[str]) -> list[str]:
    """Data stores that would be missing from an automatic deployment."""
    return sorted(engines - MANAGED_DATABASES.keys() - NO_RESOURCE_NEEDED)
