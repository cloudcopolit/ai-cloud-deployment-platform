"""The script behind `curl … | sudo sh`. It downloads one file, compares it with the fingerprint
written here, and lets the agent do the rest: joining, its folder and its service."""

from __future__ import annotations

import shlex

from app.core.config import settings
from app.core.errors import ServiceUnavailable

SCRIPT = """#!/bin/sh
# CloudPilot agent for this server. Everything it needs is in one file; `cloudpilot-agent
# uninstall` takes it away again.
set -eu
API={api}
DOWNLOAD={download}
main() {{
    key=${{1:?Copy the whole command from CloudPilot: the one-time key is missing.}}
    [ "$(id -u)" = 0 ] || {{ echo "Run this with sudo." >&2; exit 1; }}
    [ "$(uname -s)" = Linux ] && [ -d /run/systemd/system ] || {{
        echo "The agent needs Linux with systemd." >&2; exit 1; }}
    case $(uname -m) in
        x86_64) processor=amd64 sum={amd64} ;;
        aarch64 | arm64) processor=arm64 sum={arm64} ;;
        *) echo "This processor is not supported: $(uname -m)" >&2; exit 1 ;;
    esac
    folder=$(mktemp -d)
    trap 'rm -rf "$folder"' EXIT
    echo "Downloading the CloudPilot agent"
    curl -fsSL --proto '=https' --retry 3 -o "$folder/agent.tar.gz" \\
        "$DOWNLOAD/cloudpilot-agent_linux_$processor.tar.gz"
    echo "$sum  $folder/agent.tar.gz" | sha256sum -c - >/dev/null || {{
        echo "The download is not the file CloudPilot published; nothing was installed." >&2
        exit 1
    }}
    tar -xzf "$folder/agent.tar.gz" -C "$folder" cloudpilot-agent
    install -m 0755 "$folder/cloudpilot-agent" /usr/local/bin/cloudpilot-agent
    printf '%s' "$key" | /usr/local/bin/cloudpilot-agent join --api "$API"
}}
main "$@" # a broken download runs nothing: the last line starts everything
"""


def checksums() -> dict[str, str]:
    pairs = (part.partition(":") for part in settings.agent_checksums.split(",") if part)
    return {processor.strip(): digest.strip() for processor, _, digest in pairs}


def can_install() -> bool:
    return bool(settings.agent_download_url) and {"amd64", "arm64"} <= checksums().keys()


def install_script() -> str:
    if not can_install():
        raise ServiceUnavailable("The agent is not published on this installation yet.")
    sums = checksums()
    return SCRIPT.format(
        api=shlex.quote(settings.api_url.rstrip("/")),
        download=shlex.quote((settings.agent_download_url or "").rstrip("/")),
        amd64=shlex.quote(sums["amd64"]),
        arm64=shlex.quote(sums["arm64"]),
    )
