"""JVM services built with Maven or Gradle (Spring Boot, Quarkus)."""

from __future__ import annotations

import re

from cloudpilot_ai.contracts import Evidence
from cloudpilot_ai.deployment.dockerfile.context import RUNTIME_USER, Context, writable_workdir
from cloudpilot_ai.deployment.dockerfile.model import (
    BuildPlan,
    BuildStage,
    Copy,
    Run,
    Step,
    Unsupported,
)
from cloudpilot_ai.deployment.dockerfile.repo import RepoView, ServiceInput

GRADLE_FILES = ("build.gradle.kts", "build.gradle")
PORT_VARIABLE = {"Spring Boot": "SERVER_PORT", "Quarkus": "QUARKUS_HTTP_PORT"}


def java_constraint(repo: RepoView, build_file: str) -> tuple[str | None, Evidence | None]:
    text = repo.read(build_file) or ""
    patterns = (
        r"<java\.version>\s*(?:1\.)?(\d+)\s*<",
        r"<maven\.compiler\.(?:release|source|target)>\s*(?:1\.)?(\d+)\s*<",
        r"<release>\s*(\d+)\s*</release>",
        r"JavaLanguageVersion\.of\((\d+)\)",
        r"jvmToolchain\((\d+)\)",
        r"(?:sourceCompatibility|targetCompatibility)\s*=\s*['\"]?(?:JavaVersion\.VERSION_)?(?:1[._])?(\d+)",
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1), repo.evidence(build_file, "jvm_build", match.group(0))
    pinned = repo.tool_version("java")
    if pinned and (number := re.search(r"(\d+)", pinned)):
        return number.group(1), repo.evidence(".tool-versions", "version_file", pinned)
    # Build plugins of older Spring Boot lines do not support the newest Java releases.
    boot = re.search(
        r"spring-boot-starter-parent</artifactId>\s*<version>(\d+)\.", text
    ) or re.search(r"org\.springframework\.boot['\"]\)?\s*version\s*['\"](\d+)\.", text)
    if boot and (cycle := {"2": "17", "3": "21"}.get(boot.group(1))):
        return cycle, repo.evidence(build_file, "jvm_build", boot.group(0))
    return None, None


class JavaProvider:
    name = "java"

    def matches(self, repo: RepoView, service: ServiceInput) -> bool:
        return service.language in {"java", "kotlin"} and any(
            repo.exists(f) for f in ("pom.xml", *GRADLE_FILES)
        )

    def plan(self, ctx: Context) -> BuildPlan:
        repo = ctx.repo
        maven = repo.exists("pom.xml")
        build_file = "pom.xml" if maven else next(f for f in GRADLE_FILES if repo.exists(f))
        text = repo.read(build_file) or ""
        if repo.root not in {"", "."} and maven and re.search(r"<relativePath>\s*\.\.", text):
            raise Unsupported(
                "Modules that inherit a parent POM from another folder need a "
                "Dockerfile in the repository for now."
            )
        constraint, source = java_constraint(repo, build_file)
        cycle = ctx.cycle("java", constraint, source)
        quarkus = ctx.service.framework == "Quarkus"
        port = None if ctx.is_worker else ctx.port(8080)

        wrapper = "mvnw" if maven else "gradlew"
        has_wrapper = repo.exists(wrapper) and repo.has_dir(".mvn" if maven else "gradle/wrapper")
        role = "build" if has_wrapper else ("maven" if maven else "gradle")
        tool = f"./{wrapper}" if has_wrapper else ("mvn" if maven else "gradle")
        ctx.fact(
            "Build tool",
            f"{'Maven' if maven else 'Gradle'}{' (wrapper)' if has_wrapper else ''}",
            "detected",
            evidence=repo.evidence(build_file, "jvm_build"),
        )
        if maven:
            goals = f"{tool} -B -ntp -DskipTests package"
            output, cache = "target", ["/root/.m2"]
        else:
            task = (
                "quarkusBuild"
                if quarkus
                else ("bootJar" if "springframework.boot" in text else "jar")
            )
            goals = f"{tool} --no-daemon {task}"
            output, cache = "build", ["/root/.gradle"]
        ctx.assume("Tests are skipped in the image build; they belong to the repository's CI.")

        commands = []
        if has_wrapper:
            # The wrapper downloads its own build tool first. Only that download is retried: a
            # build that fails because of the code must fail once, and at once.
            commands = [
                f"chmod +x {wrapper}",
                f"({tool} --version || (sleep 5 && {tool} --version) "
                f"|| (sleep 15 && {tool} --version))",
            ]
        commands += [goals, *self._collect(output, quarkus)]
        steps: list[Step] = [
            Copy(sources=["."], destination="."),
            Run(commands=commands, cache=cache),
        ]
        env = {"JAVA_TOOL_OPTIONS": "-XX:MaxRAMPercentage=75"}
        if port:
            variable = PORT_VARIABLE.get(ctx.service.framework or "", "SERVER_PORT")
            env |= {"PORT": str(port), variable: str(port)}
        jar = "quarkus-run.jar" if quarkus else "app.jar"
        return BuildPlan(
            provider=self.name,
            stages=[
                BuildStage(name="build", image=ctx.image("java", cycle, role), steps=steps),
                BuildStage(
                    name="runtime",
                    image=ctx.image("java", cycle, "runtime"),
                    env=env,
                    steps=[
                        writable_workdir(),
                        Copy(sources=["/out/"], destination="./", from_stage="build", owned=True),
                    ],
                    user=RUNTIME_USER,
                ),
            ],
            command=["java", "-jar", jar],
            port=port,
            ignore=["target", "build", ".gradle", "**/*.class"],
        )

    @staticmethod
    def _collect(output: str, quarkus: bool) -> list[str]:
        if quarkus:
            return [f"cp -r {output}/quarkus-app /out"]
        folder = output if output == "target" else f"{output}/libs"
        skip = " ".join(f"! -name '*{s}.jar'" for s in ("-sources", "-javadoc", "-plain", "-tests"))
        return [
            "mkdir -p /out",
            f"jar=$(find {folder} -maxdepth 1 -name '*.jar' {skip} | sort | head -n 1)",
            'test -n "$jar"',
            'cp "$jar" /out/app.jar',
        ]
