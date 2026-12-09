"""Regression test for Spring Boot application.yml ReDoS fix in detect_infra.py."""

from __future__ import annotations

import time

from cloudpilot_ai.baselines import run_arm

from tests.fakes import SHA, MemoryRepo


def test_spring_application_yml_without_port_does_not_backtrack() -> None:
    indented = "\n".join(f"  option_{i}: value_{i}" for i in range(50))
    app_yml = f"server:\n{indented}\nspring:\n  application:\n    name: orders\n"
    repo = MemoryRepo(
        {
            "pom.xml": (
                "<project><dependencies><dependency>"
                "spring-boot-starter-web</dependency></dependencies></project>\n"
            ),
            "src/main/resources/application.yml": app_yml,
        }
    )
    t0 = time.monotonic()
    outcome = run_arm(
        "B1_deterministic_only",
        repo_name="acme/spring-orders",
        commit_sha=SHA,
        repository=repo,
        llm=None,
    )
    elapsed = time.monotonic() - t0
    assert elapsed < 1.0
    assert not outcome.errors
