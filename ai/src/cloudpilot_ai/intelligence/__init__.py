"""Repository intelligence: inventory, incremental caching, and boundary secret redaction."""

from cloudpilot_ai.intelligence.cache import ArtifactCache, CacheStats
from cloudpilot_ai.intelligence.inventory import build_inventory, take_scoped_snapshot
from cloudpilot_ai.intelligence.security import (
    REDACTED,
    SecretHit,
    find_secrets_hardened,
    redact_hardened,
)

__all__ = [
    "REDACTED",
    "ArtifactCache",
    "CacheStats",
    "SecretHit",
    "build_inventory",
    "find_secrets_hardened",
    "redact_hardened",
    "take_scoped_snapshot",
]
