"""The script behind `curl … | sudo sh`. It downloads one file, checks that CloudPilot signed the
release it belongs to, and lets the agent do the rest: joining, its folder and its service."""

from __future__ import annotations

import shlex
import textwrap

from app.core.config import settings
from app.core.errors import ServiceUnavailable
from app.modules.agent.schemas import Program

SCRIPT = """#!/bin/sh
# CloudPilot agent for this server. Everything it needs is in one file; `cloudpilot-agent
# uninstall` takes it away again.
set -eu
API={api}
DOWNLOAD={download}
VERSION={version}
# the key CloudPilot signs its programs with; go/README.md in its repository names it as well
KEY="{key}"

# the list of the release is signed, is of this version, and has the fingerprint of the file
is_published() {{
    {{
        echo "-----BEGIN PUBLIC KEY-----"
        printf '%s\n' "$KEY" | fold -w 64
        echo "-----END PUBLIC KEY-----"
    }} >key.pem
    openssl dgst -sha384 -verify key.pem -signature checksums.txt.sig checksums.txt \\
        >/dev/null 2>&1 &&
        [ "$(head -n 1 checksums.txt)" = "# CloudPilot programs $VERSION" ] &&
        grep "  $1\\$" checksums.txt | sha256sum -c - >/dev/null 2>&1
}}

main() {{
    key=${{1:?Copy the whole command from CloudPilot: the one-time key is missing.}}
    [ "$(id -u)" = 0 ] || {{ echo "Run this with sudo." >&2; exit 1; }}
    [ "$(uname -s)" = Linux ] && [ -d /run/systemd/system ] || {{
        echo "The agent needs Linux with systemd." >&2; exit 1; }}
    command -v openssl >/dev/null || {{
        echo "Install openssl first: it checks that the download comes from CloudPilot." >&2
        exit 1
    }}
    case $(uname -m) in
        x86_64) processor=amd64 ;;
        aarch64 | arm64) processor=arm64 ;;
        *) echo "This processor is not supported: $(uname -m)" >&2; exit 1 ;;
    esac
    folder=$(mktemp -d)
    trap 'rm -rf "$folder"' EXIT
    cd "$folder"
    echo "Downloading the CloudPilot agent $VERSION"
    archive=cloudpilot-agent_linux_$processor.tar.gz
    for file in checksums.txt checksums.txt.sig "$archive"; do
        curl -fsSL --proto '=https' --retry 3 -o "$file" "$DOWNLOAD/$file"
    done
    is_published "$archive" || {{
        echo "The download is not the file CloudPilot published; nothing was installed." >&2
        exit 1
    }}
    tar -xzf "$archive" cloudpilot-agent
    install -m 0755 "$folder/cloudpilot-agent" /usr/local/bin/cloudpilot-agent
    printf '%s' "$key" | /usr/local/bin/cloudpilot-agent join --api "$API"
}}
main "$@" # a broken download runs nothing: the last line starts everything
"""


def can_install() -> bool:
    return all((settings.agent_download_url, settings.agent_version, settings.programs_public_key))


def published() -> Program:
    if not can_install():
        raise ServiceUnavailable("The agent is not published on this installation yet.")
    folder = (settings.agent_download_url or "").rstrip("/")
    return Program(version=settings.agent_version or "", folder=folder)


def newer_than(version: str | None) -> str | None:
    """The published version, if a server runs an older one."""
    if version is None or not can_install():
        return None
    published_now = settings.agent_version or ""
    return published_now if _number(published_now) > _number(version) else None


def _number(version: str) -> tuple[int, ...]:
    """A version nobody released, like the one of a developer, is older than any."""
    parts = version.split(".")
    return tuple(int(part) for part in parts) if all(p.isdecimal() for p in parts) else ()


def install_script() -> str:
    program = published()
    return SCRIPT.format(
        api=shlex.quote(settings.api_url.rstrip("/")),
        download=shlex.quote(program.folder),
        version=shlex.quote(program.version),
        # as a key is written into a file: lines of 64 characters
        key=textwrap.fill(settings.programs_public_key or "", 64),
    )
