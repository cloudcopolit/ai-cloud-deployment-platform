"""One module per stack. Order matters: the first provider that matches plans the service."""

from __future__ import annotations

from typing import Protocol

from cloudpilot_ai.deployment.dockerfile.context import Context
from cloudpilot_ai.deployment.dockerfile.model import BuildPlan
from cloudpilot_ai.deployment.dockerfile.providers.dotnet import DotnetProvider
from cloudpilot_ai.deployment.dockerfile.providers.golang import GoProvider
from cloudpilot_ai.deployment.dockerfile.providers.java import JavaProvider
from cloudpilot_ai.deployment.dockerfile.providers.node import NodeProvider
from cloudpilot_ai.deployment.dockerfile.providers.php import PhpProvider
from cloudpilot_ai.deployment.dockerfile.providers.python import PythonProvider
from cloudpilot_ai.deployment.dockerfile.providers.ruby import RubyProvider
from cloudpilot_ai.deployment.dockerfile.providers.rust import RustProvider
from cloudpilot_ai.deployment.dockerfile.providers.static import StaticProvider
from cloudpilot_ai.deployment.dockerfile.repo import RepoView, ServiceInput


class Provider(Protocol):
    name: str

    def matches(self, repo: RepoView, service: ServiceInput) -> bool: ...

    def plan(self, ctx: Context) -> BuildPlan:
        """Plan the image, or raise ``NeedsAnswer`` / ``Unsupported``; never guess."""
        ...


PROVIDERS: tuple[Provider, ...] = (
    StaticProvider(),
    PhpProvider(),  # before Node.js: many have a package.json for their front end
    NodeProvider(),
    PythonProvider(),
    GoProvider(),
    JavaProvider(),
    RubyProvider(),
    DotnetProvider(),
    RustProvider(),
)
