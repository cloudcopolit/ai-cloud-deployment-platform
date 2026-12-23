"""Where somebody goes after signing in: the page they came for, if it is one of ours."""

from __future__ import annotations

import re

START = "/dashboard"
# the pages behind the sign-in, and the one that closes the small window of a second sign-in
_PAGES = "dashboard|projects|agents|aws|servers|account|team|invite|connect-app|signed-in"
_OURS = re.compile(rf"/(?:{_PAGES})(?:/[\w\-./%]*)?(?:\?[\w\-.=&%]*)?")


def page_of_ours(path: str | None) -> str:
    """The address is put behind our own host, so a page of somebody else cannot be reached; what
    is not plainly a page of ours leads to the start."""
    if path is None or len(path) > 500 or not _OURS.fullmatch(path):
        return START
    return path
