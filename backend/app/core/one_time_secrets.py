"""Random keys that are shown once and stored as a hash only: API tokens, invitation links and the
key in the command that connects a server. The key of a session is made the same way."""

import hashlib
import secrets

from app.core.errors import NotFound

API_TOKEN = "cpt"  # noqa: S105 - how such a key starts
INVITATION = "cpi"
SERVER_JOIN = "cps"
SESSION = "cpu"
APP_CODE = "cpo"  # a person said yes; the app exchanges it once, within a minute
APP_REFRESH = "cpr"  # an app gets its next hour with it
SUPPORT_DOOR = "cpd"  # from the console into the application, once, within a minute
SUPPORT_VISIT = "cpv"  # somebody of the staff who looks


def new_secret(kind: str) -> tuple[str, str]:
    """A key like ``cpt_…`` and what to store of it. 256 random bits need no slow hash."""
    key = f"{kind}_{secrets.token_urlsafe(32)}"
    return key, digest(key)


def digest(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def digest_of(key: str, kind: str) -> str:
    """Hash of a key somebody presents; anything that is not one of ours is simply unknown."""
    if not key.startswith(f"{kind}_") or len(key) > 100:
        raise NotFound("This key is not valid.")
    return digest(key)
