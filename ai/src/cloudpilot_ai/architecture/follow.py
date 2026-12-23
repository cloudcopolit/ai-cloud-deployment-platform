"""A new commit in a design a person already chose: what the code changed comes in, what the
person changed stays."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from cloudpilot_ai.architecture import design_architecture
from cloudpilot_ai.architecture.recommender import recompute_cost
from cloudpilot_ai.contracts import AnalysisReport, ArchitecturePlan, Component


@dataclass(frozen=True)
class Followed:
    plan: ArchitecturePlan
    # parts that came or went: a person has to see these before they are built or removed
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)  # parts whose settings follow the code

    @property
    def same(self) -> bool:
        return not (self.added or self.removed or self.changed)


def _config(mine: Component, base: Component | None, theirs: Component) -> dict[str, Any]:
    """The code's new values, except those the person set."""
    before = base.config if base else {}
    own = {k: v for k, v in mine.config.items() if k not in before or before[k] != v}
    dropped = before.keys() - mine.config.keys()
    return {k: v for k, v in {**theirs.config, **own}.items() if k not in dropped}


def follow_design(
    current: ArchitecturePlan,
    designed_from: AnalysisReport,
    report: AnalysisReport,
    *,
    source_analysis_id: UUID,
) -> Followed:
    """``current`` was made from ``designed_from`` and possibly edited; ``report`` describes the
    new commit."""
    region = current.region
    base_plan = design_architecture(
        designed_from, source_analysis_id=current.source_analysis_id, region=region
    )
    new_plan = design_architecture(report, source_analysis_id=source_analysis_id, region=region)
    if not new_plan.automated:
        return Followed(new_plan, changed=["the design"])
    base = {c.id: c for c in base_plan.components}
    mine = {c.id: c for c in current.components}
    theirs = {c.id: c for c in new_plan.components}

    kept: dict[str, Component] = {}
    changed = []
    for id_, component in mine.items():
        new = theirs.get(id_)
        if new is None:
            if id_ not in base:
                kept[id_] = component  # the person added it
            continue
        config = _config(component, base.get(id_), new)
        if (config, new.serves_service) != (component.config, component.serves_service):
            changed.append(id_)
            component = component.model_copy(
                update={"config": config, "serves_service": new.serves_service}
            )
        kept[id_] = component
    added = [id_ for id_ in theirs if id_ not in mine and id_ not in base]
    removed = [id_ for id_ in mine if id_ not in kept]
    if not (added or removed or changed):
        return Followed(current)
    kept |= {id_: theirs[id_] for id_ in added}
    components = [
        c.model_copy(update={"depends_on": [d for d in c.depends_on if d in kept]})
        for c in kept.values()
    ]
    plan = new_plan.model_copy(
        update={
            "components": components,
            "workload_profile": current.workload_profile,
            "cost": recompute_cost(
                components,
                pricing_as_of=new_plan.cost.pricing_as_of,
                region=region,
                confidence=new_plan.cost.confidence,
                archetype=new_plan.archetype,
            ),
        }
    )
    return Followed(plan, added=added, removed=removed, changed=changed)
