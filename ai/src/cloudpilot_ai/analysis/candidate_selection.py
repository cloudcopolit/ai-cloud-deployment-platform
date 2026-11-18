"""Shared eligibility rules for reportable service candidates."""

from cloudpilot_ai.analysis.facts import Facts, ServiceCandidate
from cloudpilot_ai.analysis.files import in_non_service_dir


def reportable_service_candidates(facts: Facts) -> list[ServiceCandidate]:
    """Return candidates eligible for the final report without mutating them."""
    kept: list[ServiceCandidate] = []

    for root, svc in sorted(facts.services.items()):
        if (
            root in facts.workspace_roots
            and svc.framework is None
            and (svc.dockerfile is None or svc.dockerfile in facts.shared_dockerfiles)
        ):
            continue

        if svc.service_type is None and svc.dockerfile is None and not svc.static_site:
            continue

        if (
            root != "."
            and in_non_service_dir(root + "/x")
            and svc.compose_name is None
            and svc.dockerfile is None
        ):
            continue

        kept.append(svc)

    return kept

