import logging
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx

from app.core.config import settings

logger = logging.getLogger("cloudpilot.auth")

AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
TOKEN_URL = "https://github.com/login/oauth/access_token"  # noqa: S105 - endpoint URL, not a secret
API_URL = "https://api.github.com"
TWO_FACTOR = "two_factor_authentication"  # only for the person themselves, with read:user


class GitHubError(Exception):
    pass


@dataclass
class GitHubProfile:
    github_id: str
    name: str
    email: str | None
    avatar_url: str | None
    login: str | None = None  # can change; good for recognizing somebody who was invited
    second_factor: bool | None = None  # None: GitHub did not say


def build_authorize_url(state: str) -> str:
    query = urlencode(
        {
            "client_id": settings.github_client_id,
            "redirect_uri": settings.github_redirect_uri,
            "scope": "read:user user:email",  # identity only, no repository access
            "state": state,
        }
    )
    return f"{AUTHORIZE_URL}?{query}"


def exchange_code_for_token(code: str) -> str:
    response = httpx.post(
        TOKEN_URL,
        data={
            "client_id": settings.github_client_id,
            "client_secret": settings.github_client_secret,
            "code": code,
            "redirect_uri": settings.github_redirect_uri,
        },
        headers={"Accept": "application/json"},
        timeout=10,
    )
    response.raise_for_status()
    data = response.json()
    token = data.get("access_token")
    if not token:  # GitHub returns 200 with an "error" field for a bad code
        raise GitHubError(data.get("error_description", "GitHub rejected the code"))
    return token


def fetch_profile(access_token: str) -> GitHubProfile:
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/vnd.github+json",
    }
    with httpx.Client(base_url=API_URL, headers=headers, timeout=10) as client:
        user = client.get("/user")
        user.raise_for_status()
        data = user.json()

        email = data.get("email")
        if not email:  # the email is hidden on the public profile
            # A GitHub App user token can read /user/emails only with the "Email addresses"
            # permission (403 otherwise). The email is optional, so sign-in goes on without it.
            emails = client.get("/user/emails")
            if emails.is_success:
                email = next(
                    (e["email"] for e in emails.json() if e["primary"] and e["verified"]),
                    None,
                )
            else:
                logger.warning(
                    "github_emails_unavailable",
                    extra={"context": {"status_code": emails.status_code}},
                )

    return GitHubProfile(
        github_id=str(data["id"]),  # the numeric id never changes; login names can
        name=data.get("name") or data["login"],
        email=email,
        avatar_url=data.get("avatar_url"),
        login=data["login"],
        second_factor=twice if isinstance(twice := data.get(TWO_FACTOR), bool) else None,
    )
