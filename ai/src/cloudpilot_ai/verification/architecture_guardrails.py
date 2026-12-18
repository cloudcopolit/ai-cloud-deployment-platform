"""Anti-hallucination guardrails for Phase 2-4 ArchitecturePlan, Policy citations, and IaC."""

from __future__ import annotations

import math
import re

from pydantic import Field

from cloudpilot_ai.architecture.grounded_cost import ground_cost_line
from cloudpilot_ai.aws.doc_ingestor import CITATION_ID, app_runner_policy_cards
from cloudpilot_ai.aws.policy_rag import PolicyDoc
from cloudpilot_ai.aws.vector_rag import FULL_VALID_POLICY_IDS, citation_ids
from cloudpilot_ai.contracts import (
    ArchitecturePlan,
    Component,
    ComponentType,
    PriceRateEvidence,
    RolloutStrategy,
    Strict,
)
from cloudpilot_ai.deployment.cfn_generator import DeploymentArtifact

_CITATION_RE = re.compile(rf"\[({CITATION_ID})\]")
_CITATION_ATTEMPT = re.compile(
    r"\[\s*((?:CP\.[A-Z0-9_.-]+|[A-Z]+[0-9]+-BP[0-9]+|"
    r"[A-Z]{2,10}-[A-Z0-9]{2,10}-[0-9]{2}))\s*\]",
    re.IGNORECASE,
)
_REGION_RE = re.compile(r"^[a-z]{2}-[a-z]+-\d$")
_FARGATE_VALID_MEMORY: dict[int, frozenset[int]] = {
    256: frozenset({512, 1024, 2048}),
    512: frozenset({1024, 2048, 3072, 4096}),
    1024: frozenset(range(2048, 8193, 1024)),
    2048: frozenset(range(4096, 16385, 1024)),
    4096: frozenset(range(8192, 30721, 1024)),
}
_SECRET_LEAK_RE = re.compile(
    r"(?:AKIA[0-9A-Z]{16}|"
    r"gsk_[A-Za-z0-9]{20,}|"
    r"sk-[A-Za-z0-9_-]{20,}|"
    r"ghp_[A-Za-z0-9]{20,}|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"MasterUserPassword:\s*['\"]?[A-Za-z0-9_@#$%^&*!]{6,}['\"]?)"
)


class GuardrailReport(Strict):
    """Deterministic verification result ensuring Phase 2-4 outputs are unhallucinated & safe."""

    passed: bool
    violations: list[str] = Field(default_factory=list)
    verified_policy_citations: list[str] = Field(default_factory=list)


def _find_dependency_cycle(components: list[Component]) -> list[str] | None:
    adj = {c.id: list(c.depends_on) for c in components}
    state: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=done
    path: list[str] = []

    def dfs(node: str) -> list[str] | None:
        state[node] = 1
        path.append(node)
        for nxt in adj.get(node, ()):
            if nxt not in adj:
                continue
            if state.get(nxt, 0) == 1:
                idx = path.index(nxt)
                return [*path[idx:], nxt]
            if state.get(nxt, 0) == 0:
                cyc = dfs(nxt)
                if cyc is not None:
                    return cyc
        path.pop()
        state[node] = 2
        return None

    for cid in adj:
        if state.get(cid, 0) == 0:
            cyc = dfs(cid)
            if cyc is not None:
                return cyc
    return None


def verify_architecture_guardrails(
    plan: ArchitecturePlan,
    *,
    artifact: DeploymentArtifact | None = None,
    retrieved_policy_ids: set[str] | frozenset[str] | None = None,
    retrieved_docs: list[PolicyDoc] | None = None,
    rate_catalog: dict[str, PriceRateEvidence] | None = None,
    require_grounded_cost: bool = False,
    existing_apprunner_customer: bool = False,
) -> GuardrailReport:
    """Verify DAG integrity, region, cost math, policy citation grounding, and secret safety."""
    violations: list[str] = []
    known_ids = {c.id for c in plan.components}
    grounded_ids = {cite_id for doc in (retrieved_docs or []) for cite_id in citation_ids(doc)}
    known_policies = (
        FULL_VALID_POLICY_IDS | grounded_ids | {doc.policy_id for doc in app_runner_policy_cards()}
    )
    if retrieved_policy_ids is None:
        allowed_policies = grounded_ids if retrieved_docs is not None else FULL_VALID_POLICY_IDS
    else:
        allowed_policies = known_policies & retrieved_policy_ids
        if retrieved_docs is not None:
            allowed_policies &= grounded_ids
        else:
            allowed_policies |= {
                value
                for value in retrieved_policy_ids
                if _CITATION_RE.fullmatch(f"[{value}]")
                and (value.startswith("CP.") or re.fullmatch(r"[A-Z]+[0-9]+-BP[0-9]+", value))
            }

    if not _REGION_RE.match(plan.region):
        violations.append(f"Invalid AWS region format '{plan.region}'.")

    for comp in plan.components:
        if comp.config.get("kind") == "apprunner" and not existing_apprunner_customer:
            violations.append("App Runner requires verified existing-customer eligibility.")
        if comp.type == ComponentType.ELASTICACHE:
            raw_engine = comp.config.get("engine")
            if raw_engine is not None and str(raw_engine).lower() not in {"redis", "memcached"}:
                violations.append(
                    f"ElastiCache component '{comp.id}' uses unsupported engine '{raw_engine}'."
                )
            if comp.config.get("at_rest_encryption") is False:
                violations.append(f"ElastiCache component '{comp.id}' disables at_rest_encryption.")
            if comp.config.get("transit_encryption") is False:
                violations.append(f"ElastiCache component '{comp.id}' disables transit_encryption.")
            is_multi_az = bool(comp.config.get("multi_az"))
            raw_nodes = comp.config.get("num_cache_nodes")
            if is_multi_az and raw_engine is not None and str(raw_engine).lower() == "memcached":
                violations.append(
                    f"ElastiCache Memcached component '{comp.id}' cannot enable Multi-AZ failover."
                )
            if is_multi_az and isinstance(raw_nodes, int) and raw_nodes < 2:
                violations.append(
                    f"ElastiCache component '{comp.id}' enables multi_az with "
                    f"num_cache_nodes={raw_nodes} (< 2)."
                )
        elif comp.type == ComponentType.ECS_SERVICE:
            cpu_cfg = comp.config.get("cpu")
            mem_cfg = comp.config.get("memory")
            if (
                isinstance(cpu_cfg, int)
                and not isinstance(cpu_cfg, bool)
                and isinstance(mem_cfg, int)
                and not isinstance(mem_cfg, bool)
                and mem_cfg not in _FARGATE_VALID_MEMORY.get(cpu_cfg, frozenset())
            ):
                violations.append(
                    f"ECS Fargate component '{comp.id}' uses invalid CPU/memory combination "
                    f"({cpu_cfg} CPU / {mem_cfg} MiB)."
                )
            eph_cfg = comp.config.get("ephemeral_storage_gb")
            if (
                isinstance(eph_cfg, int)
                and not isinstance(eph_cfg, bool)
                and not (21 <= eph_cfg <= 200)
            ):
                violations.append(
                    f"ECS Fargate component '{comp.id}' ephemeral_storage_gb={eph_cfg} "
                    "must be between 21 and 200 GiB."
                )
        elif comp.type == ComponentType.LAMBDA:
            l_mem = comp.config.get("memory_mb")
            if (
                isinstance(l_mem, int)
                and not isinstance(l_mem, bool)
                and not (128 <= l_mem <= 10240)
            ):
                violations.append(
                    f"Lambda component '{comp.id}' memory_mb={l_mem} must be 128..10240 MiB."
                )
        elif comp.type == ComponentType.RDS:
            if comp.config.get("storage_encrypted") is False:
                violations.append(f"RDS component '{comp.id}' disables storage_encrypted.")
        elif comp.type == ComponentType.EC2:
            if comp.config.get("root_volume_encrypted") is False:
                violations.append(f"EC2 component '{comp.id}' disables root_volume_encrypted.")
        elif comp.type == ComponentType.EFS and comp.config.get("encrypted") is False:
            violations.append(f"EFS component '{comp.id}' disables encrypted.")
        elif (
            comp.type == ComponentType.ECR and comp.config.get("image_tag_mutability") == "MUTABLE"
        ):
            violations.append(
                f"ECR component '{comp.id}' allows MUTABLE image tags; use IMMUTABLE."
            )
        for dep in comp.depends_on:
            if dep not in known_ids:
                violations.append(f"Hallucinated dependency '{dep}' on component '{comp.id}'.")
        for k, v in comp.config.items():
            if isinstance(v, str) and _SECRET_LEAK_RE.search(v):
                violations.append(
                    f"Component '{comp.id}' config '{k}' contains a hardcoded secret pattern."
                )

    cycle = _find_dependency_cycle(plan.components)
    if cycle is not None:
        violations.append(f"Circular component dependency detected: {' -> '.join(cycle)}.")

    seen_cost_ids: set[str] = set()
    for line in plan.cost.lines:
        if line.component_id not in known_ids:
            violations.append(f"CostLine references unknown component '{line.component_id}'.")
        if line.component_id in seen_cost_ids:
            violations.append(f"Duplicate CostLine for component '{line.component_id}'.")
        seen_cost_ids.add(line.component_id)
        if not math.isfinite(line.monthly_usd) or line.monthly_usd < 0:
            violations.append(
                f"Negative monthly_usd ({line.monthly_usd}) on '{line.component_id}'."
            )

    if (
        not math.isfinite(plan.cost.monthly_total)
        or abs(sum(line.monthly_usd for line in plan.cost.lines) - plan.cost.monthly_total) > 0.01
    ):
        violations.append("CostEstimate monthly_total does not equal sum of CostLines.")

    if require_grounded_cost:
        if seen_cost_ids != known_ids:
            violations.append("Grounded cost requires a line for every component.")
        expected = {
            comp.id: ground_cost_line(
                comp,
                region=plan.region,
                retrieved_docs=retrieved_docs or [],
                rate_catalog=rate_catalog or {},
            )
            for comp in plan.components
        }
        for line in plan.cost.lines:
            if line != expected.get(line.component_id):
                violations.append(f"Cost evidence or math mismatch for '{line.component_id}'.")
        partial = any(
            line.grounding is None or line.grounding.status == "unknown"
            for line in expected.values()
        )
        if plan.cost.total_is_partial != partial:
            violations.append("Cost total completeness does not match verified line coverage.")

    verified_citations: list[str] = []

    def _check_citations(text: str, location: str) -> None:
        for match in _CITATION_ATTEMPT.finditer(text):
            cid = match[1]
            if not _CITATION_RE.fullmatch(match[0]):
                violations.append(f"Malformed policy citation in {location}.")
                continue
            if cid not in known_policies and cid not in allowed_policies:
                violations.append(f"Hallucinated policy citation '[{cid}]' in {location}.")
            elif cid not in allowed_policies:
                violations.append(
                    f"Unretrieved policy citation '[{cid}]' in {location} (not in RAG context)."
                )
            elif cid not in verified_citations:
                verified_citations.append(cid)

    for assumption in plan.assumptions:
        _check_citations(assumption.statement, "assumption")
    for comp in plan.components:
        _check_citations(comp.rationale, f"component '{comp.id}' rationale")
    for risk in plan.risks:
        _check_citations(risk.message, "risk")

    _check_citations(plan.security.model_dump_json(), "security design")
    by_id = {c.id: c for c in plan.components}
    if plan.topology is not None:
        _check_citations(plan.topology.model_dump_json(), "topology design")
        for spec in plan.topology.scaling:
            scaled_comp = by_id.get(spec.component_id)
            if (
                scaled_comp is not None
                and isinstance(scaled_comp.config.get("desired_count"), int)
                and scaled_comp.config["desired_count"] != spec.desired_instances
            ):
                violations.append(
                    f"ScalingSpec desired_instances ({spec.desired_instances}) does not match "
                    f"component '{spec.component_id}' desired_count "
                    f"({scaled_comp.config['desired_count']})."
                )
    if plan.caching is not None:
        _check_citations(plan.caching.model_dump_json(), "caching design")
        for layer in plan.caching.layers:
            cached_comp = by_id.get(layer.component_id)
            if cached_comp is None:
                violations.append(
                    f"CachingDesign layer references unknown component '{layer.component_id}'."
                )
                continue
            expected_type = (
                ComponentType.ELASTICACHE
                if layer.layer == "in_memory_elasticache"
                else ComponentType.CLOUDFRONT
            )
            if cached_comp.type != expected_type:
                violations.append(
                    f"CachingDesign layer '{layer.layer}' targets '{layer.component_id}' "
                    f"of type '{cached_comp.type.value}' instead of '{expected_type.value}'."
                )
            if layer.layer == "in_memory_elasticache":
                raw_nodes = cached_comp.config.get("num_cache_nodes")
                if layer.multi_az and isinstance(raw_nodes, int) and raw_nodes < 2:
                    violations.append(
                        f"CachingDesign marks '{layer.component_id}' Multi-AZ, but component "
                        f"config sets num_cache_nodes={raw_nodes} (< 2)."
                    )
                if (
                    "multi_az" in cached_comp.config
                    and bool(cached_comp.config["multi_az"]) != layer.multi_az
                ):
                    violations.append(
                        f"CachingDesign multi_az ({layer.multi_az}) disagrees with component "
                        f"'{layer.component_id}' config ({cached_comp.config['multi_az']})."
                    )
    if plan.storage_and_memory is not None:
        _check_citations(plan.storage_and_memory.model_dump_json(), "storage and memory design")
        for vol in plan.storage_and_memory.volumes:
            vol_comp = by_id.get(vol.component_id)
            if vol_comp is None:
                violations.append(
                    f"StorageVolumeSpec references unknown component '{vol.component_id}'."
                )
                continue
            if vol.durability == "persistent" and not vol.encrypted:
                violations.append(
                    f"Persistent storage volume on '{vol.component_id}' disables encryption."
                )
        for mem in plan.storage_and_memory.memory_profiles:
            mem_comp = by_id.get(mem.component_id)
            if mem_comp is None:
                violations.append(
                    f"MemorySizingSpec references unknown component '{mem.component_id}'."
                )
                continue
            if (
                mem.compute_kind == "ecs_fargate"
                and isinstance(mem_comp.config.get("memory"), int)
                and mem_comp.config["memory"] != mem.allocated_memory_mib
            ):
                violations.append(
                    f"MemorySizingSpec ({mem.allocated_memory_mib} MiB) disagrees with ECS "
                    f"component '{mem.component_id}' memory ({mem_comp.config['memory']} MiB)."
                )
            elif (
                mem.compute_kind == "lambda"
                and isinstance(mem_comp.config.get("memory_mb"), int)
                and mem_comp.config["memory_mb"] != mem.allocated_memory_mib
            ):
                violations.append(
                    f"MemorySizingSpec ({mem.allocated_memory_mib} MiB) disagrees with Lambda "
                    f"'{mem.component_id}' memory_mb ({mem_comp.config['memory_mb']} MiB)."
                )
    if plan.deployment_manager is not None:
        dm = plan.deployment_manager
        _check_citations(dm.model_dump_json(), "deployment manager design")
        for alarm in dm.rollout_alarms:
            if alarm.component_id not in by_id:
                violations.append(
                    f"RolloutAlarmSpec '{alarm.alarm_name}' references unknown component "
                    f"'{alarm.component_id}'."
                )
        if not dm.versioning.forbid_mutable_latest_tag:
            violations.append("DeploymentManagerDesign must forbid mutable ':latest' image tags.")
        if (
            plan.deployment_safety is not None
            and plan.deployment_safety.rollout_strategy == RolloutStrategy.BLUE_GREEN
            and any(c.type == ComponentType.ECS_SERVICE for c in plan.components)
            and dm.controller != "aws_codedeploy_blue_green"
        ):
            violations.append(
                "DeploymentSafetyDesign uses 'blue_green' rollout, but DeploymentManagerDesign "
                f"controller is '{dm.controller}' instead of 'aws_codedeploy_blue_green'."
            )
    if plan.deployment_safety is not None:
        _check_citations(plan.deployment_safety.model_dump_json(), "deployment safety design")
        if (
            plan.deployment_safety.zero_downtime_capable
            and plan.deployment_safety.rollout_strategy == RolloutStrategy.ROLLING
        ):
            for comp in plan.components:
                if comp.type != ComponentType.ECS_SERVICE:
                    continue
                min_h = comp.config.get("deployment_minimum_healthy_percent")
                max_p = comp.config.get("deployment_maximum_percent")
                if isinstance(min_h, int) and min_h < 100:
                    violations.append(
                        f"ECS component '{comp.id}' sets deployment_minimum_healthy_percent="
                        f"{min_h} (< 100), violating zero-downtime rolling update safety."
                    )
                if isinstance(min_h, int) and isinstance(max_p, int) and max_p <= min_h:
                    violations.append(
                        f"ECS component '{comp.id}' sets deployment_maximum_percent={max_p} <= "
                        f"minimum_healthy_percent={min_h}, preventing rolling surge."
                    )
    for line in plan.cost.lines:
        _check_citations(line.basis, f"cost line '{line.component_id}'")
    if _SECRET_LEAK_RE.search(plan.model_dump_json()):
        violations.append("Architecture plan contains a hardcoded secret pattern.")

    if artifact is not None:
        if not artifact.validation.valid:
            violations.append(
                f"Generated {artifact.format} artifact failed structural/lint validation."
            )
        if _SECRET_LEAK_RE.search(artifact.template_yaml):
            violations.append("Generated IaC artifact contains a hardcoded secret pattern.")

    return GuardrailReport(
        passed=not violations,
        violations=violations,
        verified_policy_citations=verified_citations,
    )
