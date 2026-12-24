"""Keeps the webhook of the GitHub App in step with this installation: `python -m
app.modules.webhooks.connect`, after each release. The address and the secret are the ones the API
checks deliveries with, so a secret that was changed in the secret store needs no other step."""

from __future__ import annotations

import sys

from app.core.config import settings
from app.core.errors import UpstreamError
from app.integrations.github_app import GitHubClient, get_github_client


def connect(github: GitHubClient) -> str:
    """What happened, in words without a value."""
    if not github.app_configured or not settings.github_webhook_secret:
        return "no GitHub App or no webhook secret is configured; nothing to connect"
    if not settings.api_url.startswith("https://"):
        return "GitHub only sends to an https address; nothing was changed"
    url = f"{settings.api_url.rstrip('/')}/webhooks/github"
    arrived, sent = github.connect_webhook(url, settings.github_webhook_secret)
    return f"GitHub sends to {url}; {arrived} of the last {sent} deliveries arrived"


def main() -> int:
    try:
        print(f"webhook: {connect(get_github_client())}")
    except UpstreamError as exc:  # pushes are also looked for every few minutes
        print(f"webhook: {exc.message}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
