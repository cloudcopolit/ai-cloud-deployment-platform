"""Typed contract between detection and rendering (the BuildPlan), plus the generator's outcome.

A provider turns repository facts into a BuildPlan. The renderer turns a BuildPlan into text and
knows nothing about repositories; the validator checks the text and knows nothing about either."""

from __future__ import annotations

import hashlib
import json
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from cloudpilot_ai.contracts import GeneratedDockerfile, MissingInfo, Strict

ShortText = Annotated[str, StringConstraints(max_length=500)]
# Characters that can never break out of a Dockerfile instruction.
SafePath = Annotated[
    str, StringConstraints(pattern=r"^[A-Za-z0-9_@+=.,/ \-\[\]()*]+$", max_length=300)
]
EnvName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$", max_length=128)]
StageName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,30}$")]
OneLine = Annotated[str, StringConstraints(pattern=r"^[^\r\n]+$", max_length=2000)]


class Copy(Strict):
    kind: Literal["copy"] = "copy"
    sources: Annotated[list[SafePath], Field(min_length=1)]
    destination: SafePath
    from_stage: StageName | None = None
    owned: bool = False  # chown to the runtime user


class Run(Strict):
    kind: Literal["run"] = "run"
    commands: Annotated[list[OneLine], Field(min_length=1)]
    cache: list[SafePath] = Field(default_factory=list)  # package manager caches, never in a layer
    env: dict[EnvName, OneLine] = Field(default_factory=dict)  # for this command only
    as_user: bool = False  # after switching to the stage's user, who then owns what it writes


class WriteFile(Strict):
    kind: Literal["write"] = "write"
    destination: SafePath
    content: Annotated[str, StringConstraints(max_length=4000, strip_whitespace=False)]


class BuildArg(Strict):
    """A public, build-time value (for example ``VITE_API_URL``), empty unless it is provided."""

    kind: Literal["arg"] = "arg"
    name: EnvName


Step = Annotated[Copy | Run | WriteFile | BuildArg, Field(discriminator="kind")]


class BuildStage(Strict):
    name: StageName
    image: Annotated[str, StringConstraints(pattern=r"^[a-z0-9./_:-]+@sha256:[0-9a-f]{64}$")]
    workdir: SafePath | None = None  # where the last stage starts, when that is not /app
    env: dict[EnvName, OneLine] = Field(default_factory=dict)
    steps: list[Step] = Field(default_factory=list)
    user: str | None = None


class BuildPlan(Strict):
    """Everything the renderer needs. Hashing it identifies the build recipe."""

    schema_version: Literal["1"] = "1"
    provider: ShortText
    stages: Annotated[list[BuildStage], Field(min_length=1, max_length=5)]
    command: Annotated[list[OneLine], Field(min_length=1)]
    port: int | None = Field(default=None, ge=1, le=65535)
    ignore: list[SafePath] = Field(default_factory=list)  # extra .dockerignore entries
    release_command: OneLine | None = None  # e.g. database migrations; run by the deployment

    def digest(self) -> str:
        # what is not said does not change the fingerprint of plans from before it could be said
        said = self.model_dump(mode="json")
        for stage in said["stages"]:
            if stage["workdir"] is None:
                del stage["workdir"]
        canonical = json.dumps(said, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()


class PolicyIssue(Strict):
    code: ShortText
    message: ShortText


class Unsupported(Exception):
    """The provider recognises the stack but cannot build it correctly yet."""


class NeedsAnswer(Exception):
    """A required fact is missing or contradictory; the user must decide."""

    def __init__(self, question: MissingInfo) -> None:
        super().__init__(question.question)
        self.question = question


class GenerationOutcome(Strict):
    """Exactly one of: a Dockerfile, a question for the user, or a reason it is not possible."""

    generated: GeneratedDockerfile | None = None
    plan: BuildPlan | None = None
    question: MissingInfo | None = None
    unsupported: ShortText | None = None
