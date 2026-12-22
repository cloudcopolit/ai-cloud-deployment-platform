"""Writes a Dockerfile for every service that has none, from the facts of the analysis."""

from __future__ import annotations

from cloudpilot_ai.analysis.facts import Facts, ServiceCandidate
from cloudpilot_ai.contracts import Severity
from cloudpilot_ai.deployment.dockerfile import (
    GenerationOutcome,
    RepoView,
    ServiceInput,
    generate,
)


def plan_dockerfiles(
    facts: Facts, services: list[ServiceCandidate], answers: dict[str, str]
) -> dict[str, GenerationOutcome]:
    """Outcome per service name. A Dockerfile in the repository is always used as it is."""
    todo = [s for s in services if s.dockerfile is None and s.service_type is not None]
    # With one service the answer decides the whole plan; with several it is only one detail.
    decisive = len(services) == 1 or sum(not s.static_site for s in services) == 1
    outcomes: dict[str, GenerationOutcome] = {}
    for svc in todo:
        outcome = generate(repo_view(facts, svc.root), _input(svc), answers=answers)
        outcomes[svc.name] = outcome
        item = outcome.generated
        port = item.port if item else None
        configured = item is not None and any(
            f.name == "Port" and f.status == "detected" for f in item.facts
        )
        if port and port != svc.port and (configured or _reads_port(facts, svc.root)):
            # The image fixes the port (start configuration, or PORT that the code reads).
            svc.port, svc.port_confidence = port, 0.9
            svc.port_source = "PORT in the generated Dockerfile"
        _report(facts, svc, outcome, required=decisive)
    return outcomes


def repo_view(facts: Facts, root: str) -> RepoView:
    snapshot = facts.snapshot
    return RepoView(
        files=snapshot.files,
        paths=frozenset(snapshot.kinds),
        hashes=snapshot.hashes,
        root=root,
        env_names=frozenset(facts.env_vars),
    )


def _reads_port(facts: Facts, root: str) -> bool:
    variable = facts.env_vars.get("PORT")
    prefix = "" if root in {"", "."} else f"{root}/"
    return variable is not None and (variable.referenced_in or "").startswith(prefix)


def _input(svc: ServiceCandidate) -> ServiceInput:
    return ServiceInput(
        name=svc.name,
        root=svc.root,
        language=svc.language,
        framework=svc.framework,
        service_type=svc.service_type,
        port=svc.port,
        static_site=svc.static_site,
        needs_build=svc.needs_build,
    )


def _report(
    facts: Facts, svc: ServiceCandidate, outcome: GenerationOutcome, *, required: bool
) -> None:
    if outcome.generated:
        facts.finding(
            "DOCKERFILE_GENERATED",
            Severity.INFO,
            f"'{svc.name}' has no Dockerfile, so CloudPilot wrote one"
            + (
                " that builds the files of the site."
                if svc.static_site
                else " from the repository."
            ),
            evidence=svc.evidence[:1],
            action="Review it here. A Dockerfile you add to the repository is used instead.",
        )
        return
    if outcome.question:
        question = outcome.question
        facts.ask(
            question.key,
            question.question,
            required=required,
            options={o.value: o.label for o in question.options},
        )
    facts.finding(
        "NO_DOCKERFILE",
        Severity.WARNING,
        f"'{svc.name}' has no Dockerfile; a container deployment needs one.",
        evidence=svc.evidence[:1],
        action=outcome.unsupported
        or "Answer the question below and CloudPilot writes it, or add a Dockerfile.",
    )
