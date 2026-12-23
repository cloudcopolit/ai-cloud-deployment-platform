"""What a server says about itself. It comes from a machine CloudPilot does not control, so every
field has a type and a limit, and nothing in it is ever run."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Short = Annotated[str, Field(max_length=100)]


class Listener(BaseModel):
    model_config = ConfigDict(extra="ignore")

    port: int = Field(ge=1, le=65535)
    # empty when the agent could not tell; "cloudpilot" for CloudPilot's own proxy
    process: Short = ""


class Facts(BaseModel):
    """Newer agents may say more: unknown fields are dropped."""

    model_config = ConfigDict(extra="ignore")

    hostname: Short
    os: Short  # ubuntu, debian, rhel, rocky, almalinux (ID in /etc/os-release)
    os_version: Short
    os_name: Short
    arch: Short  # amd64, arm64
    cpus: int = Field(ge=1, le=4096)
    memory_mb: int = Field(ge=1, le=2**30)
    disk_total_gb: float = Field(ge=0)
    disk_free_gb: float = Field(ge=0)
    docker: Short = ""  # version; empty: not installed
    compose: Short = ""
    listeners: list[Listener] = Field(default_factory=list, max_length=500)
    # what the agent knows beyond the first plans
    can: list[Short] = Field(default_factory=list, max_length=20)

    def used_by(self, port: int) -> str | None:
        """The program that listens there, unless it is CloudPilot's own proxy."""
        for listener in self.listeners:
            if listener.port == port and listener.process != "cloudpilot":
                return listener.process or "another program"
        return None


# ID in /etc/os-release -> versions the agent knows how to install Docker on
SUPPORTED = {
    "ubuntu": ("22.04", "24.04", "26.04"),
    "debian": ("12", "13"),
    "rhel": ("8", "9", "10"),
    "rocky": ("8", "9", "10"),
    "almalinux": ("8", "9", "10"),
}
ARCHITECTURES = ("amd64", "arm64")


def is_supported(facts: Facts) -> bool:
    versions = SUPPORTED.get(facts.os, ())
    major = facts.os_version.split(".")[0]
    return facts.arch in ARCHITECTURES and (facts.os_version in versions or major in versions)
