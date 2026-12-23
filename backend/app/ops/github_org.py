"""Who somebody is, according to GitHub: a member of our organization with two-factor
authentication. The token is used for these questions and forgotten."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlencode

import httpx

from app.core.config import settings
from app.ops.settings import ops_settings


class Refused(Exception):
    """The code is part of an address; it says what went wrong and names nobody."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Person:
    github_id: str
    login: str
    name: str | None


def callback_url() -> str:
    return f"{ops_settings.url.rstrip('/')}/api/auth/callback"


def authorize_url(state: str) -> str:
    query = urlencode(
        {
            "client_id": ops_settings.github_client_id,
            "redirect_uri": callback_url(),
            # read:user also tells whether two-factor authentication is on
            "scope": "read:user read:org",
            "state": state,
            "allow_signup": "false",
        }
    )
    return f"{ops_settings.github_web_url}/login/oauth/authorize?{query}"


def _token(code: str) -> str:
    answer = httpx.post(
        f"{ops_settings.github_web_url}/login/oauth/access_token",
        data={
            "client_id": ops_settings.github_client_id,
            "client_secret": ops_settings.github_client_secret,
            "code": code,
            "redirect_uri": callback_url(),
        },
        headers={"Accept": "application/json"},
        timeout=10,
    )
    answer.raise_for_status()
    token = answer.json().get("access_token")
    if not token:
        raise Refused("github_failed")
    return str(token)


def identify(code: str) -> Person:
    try:
        headers = {
            "Authorization": f"Bearer {_token(code)}",
            "Accept": "application/vnd.github+json",
        }
        with httpx.Client(base_url=settings.github_api_url, headers=headers, timeout=10) as client:
            user = client.get("/user").raise_for_status().json()
            member = client.get(f"/user/memberships/orgs/{ops_settings.github_org}")
    except httpx.HTTPError:
        raise Refused("github_failed") from None
    # 403: the organization has not allowed this OAuth app; 404: not a member
    if member.status_code == httpx.codes.FORBIDDEN:
        raise Refused("app_not_allowed")
    if not member.is_success or member.json().get("state") != "active":
        raise Refused("not_a_member")
    if user.get("two_factor_authentication") is not True:
        raise Refused("two_factor")
    return Person(str(user["id"]), str(user["login"]).lower(), user.get("name"))
