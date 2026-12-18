"""Phase 3: Chat intent parser, drag-and-drop event adapter, canonical merge, and live diff."""

from __future__ import annotations

import logging
import re
from typing import Literal

from pydantic import Field

from cloudpilot_ai.architecture.recommender import recompute_cost
from cloudpilot_ai.aws.policy_rag import retrieve_policies
from cloudpilot_ai.contracts import (
    ArchitecturePlan,
    CacheLayerSpec,
    CachingDesign,
    Component,
    ComponentType,
    MemorySizingSpec,
    StorageVolumeSpec,
    Strict,
    WorkloadProfile,
)
from cloudpilot_ai.deployment.cfn_generator import (
    TemplateValidationResult,
    generate_cfn_template,
    validate_cfn_template,
)
from cloudpilot_ai.ports import LLMGateway

EditOpKind = Literal[
    "add_component",
    "remove_component",
    "update_config",
    "connect",
    "disconnect",
    "replace_type",
]


class EditOperation(Strict):
    """Canonical edit operation produced by either chat parsing or drag-and-drop canvas events."""

    op: EditOpKind
    component_id: str
    component_type: ComponentType | None = None
    target_id: str | None = None
    config_patch: dict[str, str | int | float | bool | list[str] | None] = Field(
        default_factory=dict
    )
    rationale: str | None = None
    source: Literal["chat", "canvas"] = "chat"
    timestamp_seq: int = 0


class CanvasEvent(Strict):
    """Structured drag-and-drop event emitted by the frontend architecture canvas."""

    event_type: Literal[
        "resource_added",
        "resource_removed",
        "resource_updated",
        "resources_connected",
        "resources_disconnected",
    ]
    resource_id: str
    resource_type: ComponentType | None = None
    target_id: str | None = None
    config: dict[str, str | int | float | bool | list[str] | None] = Field(default_factory=dict)
    rationale: str | None = None
    timestamp_seq: int = 0


class ClarificationNeeded(Strict):
    """High-signal follow-up questions when workload requirements are incomplete."""

    questions: list[str]
    inferred_partial: dict[str, str | int | float] = Field(default_factory=dict)


def clarify_workload(
    conversation_history: list[str] | str,
    *,
    llm: LLMGateway | None = None,
) -> WorkloadProfile | ClarificationNeeded:
    """Elicit or extract a WorkloadProfile from conversation history before Phase 2.

    Asks at most 3 high-signal questions (expected users, region, availability target)
    when key parameters are missing, instead of presenting a full form.
    """
    text = (
        "\n".join(conversation_history)
        if isinstance(conversation_history, list)
        else conversation_history
    )
    low = text.lower()
    inferred: dict[str, str | int | float] = {}

    # 1. Expected user count (e.g., "10k users", "100K", "500 users")
    u_match = re.search(r"(\d+(?:\.\d+)?)\s*([km])?\s*(?:users|dau|mau|customers)?", low)
    if u_match and any(
        k in low for k in ("user", "dau", "mau", "customer", "k ", "k,", "m ", "traffic")
    ):
        num = float(u_match.group(1))
        suffix = u_match.group(2)
        if suffix == "k":
            num *= 1_000
        elif suffix == "m":
            num *= 1_000_000
        inferred["expected_users"] = max(1, int(num))

    # 2. AWS Region
    r_match = re.search(r"\b([a-z]{2}-[a-z]+-\d)\b", low)
    if r_match:
        inferred["region"] = r_match.group(1)

    # 3. Availability target
    sla_match = re.search(r"\b(99\.\d{1,3})\s*%?", low)
    if sla_match:
        inferred["availability_target"] = float(sla_match.group(1))
    elif "multi-az" in low or "high availability" in low:
        inferred["availability_target"] = 99.99

    # 4. Peak-to-average ratio
    peak_match = re.search(r"(\d+(?:\.\d+)?)\s*x\b", low)
    if peak_match:
        inferred["peak_to_avg_ratio"] = float(peak_match.group(1))

    # 5. Monthly data growth
    gb_match = re.search(r"(\d+(?:\.\d+)?)\s*gb(?:/mo|/month|\s*per\s*month)?", low)
    if gb_match:
        inferred["monthly_data_growth_gb"] = float(gb_match.group(1))

    if llm is not None and llm.available and len(inferred) < 2:
        complete_structured = getattr(llm, "complete_structured", None)
        if callable(complete_structured):
            try:
                resp = complete_structured(
                    system=(
                        "Extract WorkloadProfile fields (expected_users, peak_to_avg_ratio, "
                        "region, monthly_data_growth_gb, availability_target) "
                        "from the conversation."
                    ),
                    user=text,
                    schema=WorkloadProfile,
                )
                if isinstance(resp.data, WorkloadProfile):
                    return resp.data
            except Exception as exc:
                logging.getLogger(__name__).warning("LLM clarify_workload fallback: %s", exc)

    questions: list[str] = []
    if "expected_users" not in inferred:
        questions.append("Roughly how many active users do you expect (e.g., 1K, 10K, 100K)?")
    if "region" not in inferred:
        questions.append("Which AWS region should we target (e.g., us-east-1, eu-west-1)?")
    if "availability_target" not in inferred and len(questions) < 3:
        questions.append(
            "What availability SLA do you need (e.g., 99.9% standard vs 99.99% Multi-AZ)?"
        )

    if "expected_users" not in inferred or "region" not in inferred:
        return ClarificationNeeded(questions=questions[:3], inferred_partial=inferred)

    return WorkloadProfile(
        expected_users=int(inferred["expected_users"]),
        region=str(inferred["region"]),
        peak_to_avg_ratio=float(inferred.get("peak_to_avg_ratio", 3.0)),
        monthly_data_growth_gb=float(inferred.get("monthly_data_growth_gb", 5.0)),
        availability_target=float(inferred.get("availability_target", 99.9)),
    )


class ChatEditIntent(Strict):
    """Structured LLM or rule-parsed edit operations from a natural-language chat turn."""

    operations: list[EditOperation] = Field(default_factory=list)
    explanation: str = ""
    requires_clarification: bool = False
    clarification_question: str | None = None


class EditSessionResult(Strict):
    """Canonical output of one Phase 3 turn: merged state, diff, and regenerated YAML."""

    plan: ArchitecturePlan
    applied_ops: list[EditOperation]
    conflicts: list[str] = Field(default_factory=list)
    diff_summary: list[str] = Field(default_factory=list)
    template_yaml: str
    template_validation: TemplateValidationResult


def canvas_event_to_op(event: CanvasEvent) -> EditOperation:
    """Convert a frontend drag-and-drop CanvasEvent into a canonical EditOperation."""
    mapping: dict[str, EditOpKind] = {
        "resource_added": "add_component",
        "resource_removed": "remove_component",
        "resource_updated": "update_config",
        "resources_connected": "connect",
        "resources_disconnected": "disconnect",
    }
    return EditOperation(
        op=mapping[event.event_type],
        component_id=event.resource_id,
        component_type=event.resource_type,
        target_id=event.target_id,
        config_patch=dict(event.config),
        rationale=event.rationale or f"Added via canvas ({event.event_type})",
        source="canvas",
        timestamp_seq=event.timestamp_seq,
    )


def _deterministic_chat_parse(message: str, plan: ArchitecturePlan, seq: int) -> ChatEditIntent:
    """Rule-based fallback parser for common architecture editing commands."""
    low = message.lower().strip()
    ops: list[EditOperation] = []
    comp_ids = {c.id for c in plan.components}
    vpc_id = next((c.id for c in plan.components if c.type == ComponentType.VPC), None)

    # 1. "add an ALB in front of <target>" / "add alb"
    if "add" in low and ("alb" in low or "load balancer" in low):
        alb_id = "alb" if "alb" not in comp_ids else f"alb-{len(comp_ids) + 1}"
        ops.append(
            EditOperation(
                op="add_component",
                component_id=alb_id,
                component_type=ComponentType.ALB,
                config_patch={"scheme": "internet-facing", "listener": "HTTP:80"},
                rationale="Added Application Load Balancer per user chat request.",
                source="chat",
                timestamp_seq=seq,
            )
        )
        if vpc_id:
            ops.append(
                EditOperation(
                    op="connect",
                    component_id=alb_id,
                    target_id=vpc_id,
                    source="chat",
                    timestamp_seq=seq + 1,
                )
            )
        for c in plan.components:
            if c.type in {ComponentType.ECS_SERVICE, ComponentType.EC2, ComponentType.OTHER} and (
                c.id in low or "ec2" in low or "ecs" in low or "service" in low
            ):
                ops.append(
                    EditOperation(
                        op="connect",
                        component_id=c.id,
                        target_id=alb_id,
                        source="chat",
                        timestamp_seq=seq + 2,
                    )
                )

    # 2. "switch the DB to Aurora" / "change rds to aurora"
    if ("switch" in low or "change" in low or "migrate" in low) and "aurora" in low:
        db_comp = next((c for c in plan.components if c.type == ComponentType.RDS), None)
        if db_comp:
            ops.append(
                EditOperation(
                    op="update_config",
                    component_id=db_comp.id,
                    config_patch={"engine": "aurora-postgresql", "instance_class": "db.serverless"},
                    rationale="Switched RDS database engine to Amazon Aurora PostgreSQL.",
                    source="chat",
                    timestamp_seq=seq,
                )
            )

    # 3. "add memcached" / "add redis" / "add elasticache" / "add cloudfront"
    if "add" in low and "memcached" in low:
        cid = (
            "cache-memcached" if "cache-memcached" not in comp_ids else f"cache-{len(comp_ids) + 1}"
        )
        ops.append(
            EditOperation(
                op="add_component",
                component_id=cid,
                component_type=ComponentType.ELASTICACHE,
                config_patch={
                    "engine": "memcached",
                    "node_type": "cache.t4g.micro",
                    "num_cache_nodes": 1,
                    "multi_az": False,
                    "at_rest_encryption": True,
                    "transit_encryption": True,
                },
                rationale="Added Amazon ElastiCache Memcached node per user chat request.",
                source="chat",
                timestamp_seq=seq,
            )
        )
        if vpc_id:
            ops.append(
                EditOperation(
                    op="connect",
                    component_id=cid,
                    target_id=vpc_id,
                    source="chat",
                    timestamp_seq=seq + 1,
                )
            )
    elif "add" in low and ("redis" in low or "elasticache" in low or re.search(r"\bcache\b", low)):
        cid = "cache-redis" if "cache-redis" not in comp_ids else f"cache-{len(comp_ids) + 1}"
        ops.append(
            EditOperation(
                op="add_component",
                component_id=cid,
                component_type=ComponentType.ELASTICACHE,
                config_patch={
                    "engine": "redis",
                    "node_type": "cache.t4g.micro",
                    "num_cache_nodes": 1,
                    "multi_az": False,
                    "at_rest_encryption": True,
                    "transit_encryption": True,
                },
                rationale="Added Amazon ElastiCache Redis node per user chat request.",
                source="chat",
                timestamp_seq=seq,
            )
        )
        if vpc_id:
            ops.append(
                EditOperation(
                    op="connect",
                    component_id=cid,
                    target_id=vpc_id,
                    source="chat",
                    timestamp_seq=seq + 1,
                )
            )

    if "add" in low and ("cloudfront" in low or re.search(r"\bcdn\b", low)):
        cf_id = "cdn" if "cdn" not in comp_ids else f"cdn-{len(comp_ids) + 1}"
        alb_comp = next((c for c in plan.components if c.type == ComponentType.ALB), None)
        s3_comp = next((c for c in plan.components if c.type == ComponentType.S3), None)
        origin_comp = alb_comp or s3_comp
        origin_type = "alb" if alb_comp is not None else "s3"
        ops.append(
            EditOperation(
                op="add_component",
                component_id=cf_id,
                component_type=ComponentType.CLOUDFRONT,
                config_patch={
                    "origin_type": origin_type,
                    "https_only": True,
                    "default_ttl_sec": 300 if origin_type == "alb" else 86400,
                },
                rationale="Added Amazon CloudFront CDN edge cache per user chat request.",
                source="chat",
                timestamp_seq=seq,
            )
        )
        if origin_comp is not None:
            ops.append(
                EditOperation(
                    op="connect",
                    component_id=cf_id,
                    target_id=origin_comp.id,
                    source="chat",
                    timestamp_seq=seq + 1,
                )
            )

    # 4. "add ec2" / "add nginx" / "add efs"
    if "add" in low and ("efs" in low or "shared storage" in low):
        efs_id = "shared-efs" if "shared-efs" not in comp_ids else f"efs-{len(comp_ids) + 1}"
        ops.append(
            EditOperation(
                op="add_component",
                component_id=efs_id,
                component_type=ComponentType.EFS,
                config_patch={
                    "encrypted": True,
                    "performance_mode": "generalPurpose",
                    "throughput_mode": "bursting",
                    "storage_gb": 20,
                },
                rationale="Added encrypted Amazon EFS shared POSIX filesystem per chat request.",
                source="chat",
                timestamp_seq=seq,
            )
        )
        if vpc_id:
            ops.append(
                EditOperation(
                    op="connect",
                    component_id=efs_id,
                    target_id=vpc_id,
                    source="chat",
                    timestamp_seq=seq + 1,
                )
            )

    if "add" in low and "ec2" in low:
        ec2_id = "ec2-app" if "ec2-app" not in comp_ids else f"ec2-{len(comp_ids) + 1}"
        ops.append(
            EditOperation(
                op="add_component",
                component_id=ec2_id,
                component_type=ComponentType.EC2,
                config_patch={"instance_type": "t4g.micro"},
                rationale="Added Amazon EC2 compute instance per user chat request.",
                source="chat",
                timestamp_seq=seq,
            )
        )

    if "add" in low and "nginx" in low:
        nginx_id = "nginx" if "nginx" not in comp_ids else f"nginx-{len(comp_ids) + 1}"
        ops.append(
            EditOperation(
                op="add_component",
                component_id=nginx_id,
                component_type=ComponentType.NGINX,
                config_patch={
                    "listen_ports": ["80", "443"],
                    "tls_termination": "lets_encrypt_certbot",
                    "reload_cmd": "nginx -t && nginx -s reload",
                },
                rationale="Added Nginx reverse proxy per user chat request.",
                source="chat",
                timestamp_seq=seq,
            )
        )

    # 5. "scale ... to N"
    scale_match = re.search(r"scale\s+.*?\bto\s+(\d+)", low)
    if scale_match:
        desired = int(scale_match.group(1))
        for c in plan.components:
            if c.type == ComponentType.ECS_SERVICE:
                ops.append(
                    EditOperation(
                        op="update_config",
                        component_id=c.id,
                        config_patch={"desired_count": desired},
                        rationale=f"Scaled {c.id} desired_count to {desired}.",
                        source="chat",
                        timestamp_seq=seq,
                    )
                )

    # 6. "connect <src> to <dst>" / "attach <src> to <dst>"
    conn_match = re.search(
        r"(?:connect|attach|link)\s+([a-z][a-z0-9_-]*)\s+(?:to|with)\s+([a-z][a-z0-9_-]*)",
        low,
    )
    if conn_match:
        src_id, dst_id = conn_match.group(1), conn_match.group(2)
        if src_id in comp_ids and dst_id in comp_ids:
            ops.append(
                EditOperation(
                    op="connect",
                    component_id=src_id,
                    target_id=dst_id,
                    source="chat",
                    timestamp_seq=seq,
                )
            )

    # 7. "disconnect <src> from <dst>" / "detach <src> from <dst>"
    disc_match = re.search(
        r"(?:disconnect|detach|unlink)\s+([a-z][a-z0-9_-]*)\s+from\s+([a-z][a-z0-9_-]*)",
        low,
    )
    if disc_match:
        src_id, dst_id = disc_match.group(1), disc_match.group(2)
        if src_id in comp_ids and dst_id in comp_ids:
            ops.append(
                EditOperation(
                    op="disconnect",
                    component_id=src_id,
                    target_id=dst_id,
                    source="chat",
                    timestamp_seq=seq,
                )
            )

    # 8. "replace <id> with <type>" / "convert <id> to <type>"
    rep_match = re.search(
        r"(?:replace|convert)\s+([a-z][a-z0-9_-]*)\s+(?:with|to)\s+([a-z_]+)",
        low,
    )
    if rep_match and rep_match.group(1) in comp_ids:
        cid = rep_match.group(1)
        raw_type = rep_match.group(2).strip()
        type_aliases = {
            "lambda": ComponentType.LAMBDA,
            "ecs": ComponentType.ECS_SERVICE,
            "ecs_service": ComponentType.ECS_SERVICE,
            "ec2": ComponentType.EC2,
            "nginx": ComponentType.NGINX,
            "sqs": ComponentType.SQS,
            "rds": ComponentType.RDS,
            "elasticache": ComponentType.ELASTICACHE,
            "redis": ComponentType.ELASTICACHE,
            "s3": ComponentType.S3,
            "efs": ComponentType.EFS,
            "alb": ComponentType.ALB,
        }
        if raw_type in type_aliases:
            ops.append(
                EditOperation(
                    op="replace_type",
                    component_id=cid,
                    component_type=type_aliases[raw_type],
                    rationale=f"Replaced {cid} component type with {type_aliases[raw_type].value}.",
                    source="chat",
                    timestamp_seq=seq,
                )
            )

    # 9. "remove <id>"
    rem_match = re.search(r"(?:remove|delete)\s+([a-z][a-z0-9_-]*)", low)
    if rem_match and rem_match.group(1) in comp_ids:
        target = rem_match.group(1)
        ops.append(
            EditOperation(
                op="remove_component",
                component_id=target,
                source="chat",
                timestamp_seq=seq,
            )
        )

    if not ops:
        return ChatEditIntent(
            operations=[],
            explanation="Could not map message to an architecture edit.",
            requires_clarification=True,
            clarification_question=(
                "Which component ID and change would you like (e.g., add ALB, switch DB to Aurora)?"
            ),
        )
    return ChatEditIntent(
        operations=ops,
        explanation=f"Parsed {len(ops)} architecture edit operation(s) from chat.",
    )


def parse_chat_edits(
    message: str,
    current_plan: ArchitecturePlan,
    *,
    llm: LLMGateway | None = None,
    base_seq: int = 1,
) -> ChatEditIntent:
    """Parse a natural-language edit request into structured EditOperations."""
    if llm is not None and llm.available:
        complete_structured = getattr(llm, "complete_structured", None)
        if callable(complete_structured):
            comp_desc = ", ".join(
                f"{c.id} ({c.type.value}, deps={c.depends_on})" for c in current_plan.components
            )
            try:
                resp = complete_structured(
                    system=(
                        "You convert user architecture chat instructions into EditOperation JSON. "
                        "Use existing component_ids when modifying/connecting. "
                        "Allowed op values: add_component, remove_component, update_config, "
                        "connect, disconnect, replace_type. "
                        "Allowed component_type values: ecs_service, ec2, nginx, lambda, alb, "
                        "rds, elasticache, s3, efs, cloudfront, ecr, secrets_manager, vpc, "
                        "route53, cloudwatch, sqs, other."
                    ),
                    user=f"Current components: {comp_desc}\nUser message: {message}",
                    schema=ChatEditIntent,
                )
                if isinstance(resp.data, ChatEditIntent) and (
                    resp.data.operations or resp.data.requires_clarification
                ):
                    fixed_ops = [
                        op.model_copy(update={"source": "chat", "timestamp_seq": base_seq + idx})
                        for idx, op in enumerate(resp.data.operations)
                    ]
                    return resp.data.model_copy(update={"operations": fixed_ops})
            except Exception as exc:
                logging.getLogger(__name__).warning(
                    "LLM chat parse failed, using fallback: %s", exc
                )
    return _deterministic_chat_parse(message, current_plan, base_seq)


def _would_create_cycle(components: dict[str, Component], source: str, target: str) -> bool:
    if source == target:
        return True
    # Adding edge source -> target creates a cycle iff source is reachable from target
    stack = [target]
    seen: set[str] = set()
    while stack:
        cur = stack.pop()
        if cur == source:
            return True
        if cur in seen:
            continue
        seen.add(cur)
        comp = components.get(cur)
        if comp:
            stack.extend(comp.depends_on)
    return False


def apply_edits_and_merge(
    plan: ArchitecturePlan,
    *,
    chat_ops: list[EditOperation] = (),  # type: ignore[assignment]
    canvas_events: list[CanvasEvent] = (),  # type: ignore[assignment]
) -> tuple[ArchitecturePlan, list[EditOperation], list[str], list[str]]:
    """Merge chat operations and drag-and-drop canvas events into a canonical ArchitecturePlan.

    Conflict-resolution rules:
    1. Sort operations by (timestamp_seq, source_rank) where canvas (rank 1) overrides chat (rank 0)
       on identical timestamp_seq.
    2. Removing a component strips dangling depends_on references and cost lines.
    3. Connecting two components rejects self-loops and dependency cycles.
    4. CostEstimate is recomputed deterministically after every merged batch.
    """
    all_ops = list(chat_ops) + [canvas_event_to_op(ev) for ev in canvas_events]
    all_ops.sort(key=lambda op: (op.timestamp_seq, 1 if op.source == "canvas" else 0))

    comp_map: dict[str, Component] = {c.id: c.model_copy(deep=True) for c in plan.components}
    applied: list[EditOperation] = []
    conflicts: list[str] = []
    diff: list[str] = []
    updated_in_batch: set[str] = set()

    for op in all_ops:
        if op.op == "add_component":
            if op.component_id in comp_map:
                conflicts.append(
                    f"add_component({op.component_id}) skipped: component already exists."
                )
                continue
            ctype = op.component_type or ComponentType.OTHER
            comp_map[op.component_id] = Component(
                id=op.component_id,
                type=ctype,
                config=dict(op.config_patch),
                depends_on=[],
                rationale=(op.rationale or f"Added {ctype.value} via {op.source}.")[:500],
            )
            applied.append(op)
            diff.append(f"+ Added {op.component_id} ({ctype.value}) via {op.source}")

        elif op.op == "remove_component":
            if op.component_id not in comp_map:
                conflicts.append(
                    f"remove_component({op.component_id}) skipped: component not found."
                )
                continue
            if op.component_id in updated_in_batch:
                conflicts.append(
                    f"update_config({op.component_id}) superseded by {op.source} "
                    f"remove_component({op.component_id})."
                )
            del comp_map[op.component_id]
            for other in comp_map.values():
                if op.component_id in other.depends_on:
                    other.depends_on = [d for d in other.depends_on if d != op.component_id]
            applied.append(op)
            diff.append(f"- Removed {op.component_id} via {op.source}")

        elif op.op == "update_config":
            comp = comp_map.get(op.component_id)
            if comp is None:
                conflicts.append(f"update_config({op.component_id}) skipped: component not found.")
                continue
            merged_cfg = {**comp.config, **op.config_patch}
            comp_map[op.component_id] = comp.model_copy(
                update={
                    "config": merged_cfg,
                    "rationale": (op.rationale or comp.rationale)[:500],
                }
            )
            updated_in_batch.add(op.component_id)
            applied.append(op)
            diff.append(f"~ Updated {op.component_id} config {op.config_patch} via {op.source}")

        elif op.op == "replace_type":
            comp = comp_map.get(op.component_id)
            if comp is None or op.component_type is None:
                conflicts.append(
                    f"replace_type({op.component_id}) skipped: missing component or type."
                )
                continue
            merged_cfg = {**comp.config, **op.config_patch}
            comp_map[op.component_id] = comp.model_copy(
                update={
                    "type": op.component_type,
                    "config": merged_cfg,
                    "rationale": (op.rationale or comp.rationale)[:500],
                }
            )
            applied.append(op)
            diff.append(
                f"~ Replaced {op.component_id} type -> {op.component_type.value} via {op.source}"
            )

        elif op.op == "connect":
            if not op.target_id or op.component_id not in comp_map or op.target_id not in comp_map:
                conflicts.append(
                    f"connect({op.component_id} -> {op.target_id}) skipped: unknown endpoint."
                )
                continue
            if _would_create_cycle(comp_map, op.component_id, op.target_id):
                conflicts.append(
                    f"connect({op.component_id} -> {op.target_id}) rejected: introduces cycle."
                )
                continue
            src = comp_map[op.component_id]
            if op.target_id not in src.depends_on:
                src.depends_on = [*src.depends_on, op.target_id]
                applied.append(op)
                diff.append(
                    f"-> Connected {op.component_id} depends_on {op.target_id} ({op.source})"
                )

        elif op.op == "disconnect":
            disc_src = comp_map.get(op.component_id)
            if disc_src is None or not op.target_id:
                conflicts.append(
                    f"disconnect({op.component_id} -> {op.target_id}) skipped: unknown endpoint."
                )
                continue
            if op.target_id in disc_src.depends_on:
                disc_src.depends_on = [d for d in disc_src.depends_on if d != op.target_id]
                applied.append(op)
                diff.append(f"x Disconnected {op.component_id} from {op.target_id} ({op.source})")

    new_components = list(comp_map.values())
    new_cost = recompute_cost(
        new_components,
        pricing_as_of=plan.cost.pricing_as_of,
        region=plan.region,
        confidence=plan.cost.confidence,
    )
    cost_delta = round(new_cost.monthly_total - plan.cost.monthly_total, 2)
    if cost_delta != 0:
        sign = "+" if cost_delta > 0 else ""
        diff.append(
            f"$ Monthly cost: ${plan.cost.monthly_total:.2f} -> ${new_cost.monthly_total:.2f} "
            f"({sign}${cost_delta:.2f}/mo)"
        )

    known = set(comp_map)
    updated_topology = plan.topology
    if updated_topology is not None:
        new_routes = [r for r in updated_topology.ingress_routes if r.target_component_id in known]
        new_links = [
            link
            for link in updated_topology.service_links
            if link.source_component_id in known and link.target_component_id in known
        ]
        new_scaling = []
        for spec in updated_topology.scaling:
            if spec.component_id not in known:
                continue
            comp_cfg = comp_map[spec.component_id].config
            des = int(str(comp_cfg.get("desired_count") or spec.desired_instances))
            min_i = min(des, int(str(comp_cfg.get("min_capacity") or spec.min_instances)))
            max_i = max(des, int(str(comp_cfg.get("max_capacity") or spec.max_instances)))
            new_scaling.append(
                spec.model_copy(
                    update={
                        "min_instances": max(1, min_i),
                        "desired_instances": max(1, des),
                        "max_instances": max(1, max_i),
                    }
                )
            )
        new_proxy = updated_topology.reverse_proxy
        if new_proxy is not None:
            valid_upstreams = [u for u in new_proxy.upstreams if u.target_component_id in known]
            new_proxy = (
                new_proxy.model_copy(update={"upstreams": valid_upstreams})
                if valid_upstreams
                else None
            )
        updated_topology = updated_topology.model_copy(
            update={
                "ingress_routes": new_routes,
                "service_links": new_links,
                "scaling": new_scaling,
                "multi_server": any(
                    s.max_instances > 1 or s.desired_instances > 1 for s in new_scaling
                ),
                "reverse_proxy": new_proxy,
            }
        )

    updated_safety = plan.deployment_safety
    if updated_safety is not None:
        updated_safety = updated_safety.model_copy(
            update={
                "health_checks": [
                    hc for hc in updated_safety.health_checks if hc.component_id in known
                ]
            }
        )

    updated_caching = plan.caching
    if updated_caching is not None:
        new_layers: list[CacheLayerSpec] = []
        seen_cache_ids: set[str] = set()
        for layer in updated_caching.layers:
            if layer.component_id not in known:
                continue
            comp = comp_map[layer.component_id]
            seen_cache_ids.add(layer.component_id)
            if comp.type == ComponentType.ELASTICACHE:
                eng_raw = str(comp.config.get("engine") or layer.engine).lower()
                eng_lit: Literal["redis", "memcached"] = (
                    "memcached" if eng_raw == "memcached" else "redis"
                )
                multi_az = bool(comp.config.get("multi_az", layer.multi_az))
                if eng_lit == "memcached":
                    multi_az = False
                num_nodes = max(
                    1,
                    int(
                        str(
                            comp.config.get("num_cache_nodes")
                            or (2 if multi_az else layer.num_nodes)
                        )
                    ),
                )
                if eng_lit == "redis" and multi_az and num_nodes < 2:
                    num_nodes = 2
                new_layers.append(
                    layer.model_copy(
                        update={
                            "engine": eng_lit,
                            "node_type": str(comp.config.get("node_type") or layer.node_type),
                            "num_nodes": num_nodes,
                            "multi_az": multi_az,
                            "encryption_at_rest": bool(
                                comp.config.get("at_rest_encryption", layer.encryption_at_rest)
                            ),
                            "encryption_in_transit": bool(
                                comp.config.get("transit_encryption", layer.encryption_in_transit)
                            ),
                        }
                    )
                )
            elif comp.type == ComponentType.CLOUDFRONT:
                new_layers.append(
                    layer.model_copy(
                        update={
                            "default_ttl_sec": int(
                                str(comp.config.get("default_ttl_sec") or layer.default_ttl_sec)
                            ),
                        }
                    )
                )
        for comp in new_components:
            if comp.id in seen_cache_ids:
                continue
            if comp.type == ComponentType.ELASTICACHE:
                eng_raw = str(comp.config.get("engine") or "redis").lower()
                eng_lit = "memcached" if eng_raw == "memcached" else "redis"
                multi_az = bool(comp.config.get("multi_az", False)) and eng_lit == "redis"
                num_nodes = max(
                    1, int(str(comp.config.get("num_cache_nodes") or (2 if multi_az else 1)))
                )
                if eng_lit == "redis" and multi_az and num_nodes < 2:
                    num_nodes = 2
                new_layers.append(
                    CacheLayerSpec(
                        component_id=comp.id,
                        layer="in_memory_elasticache",
                        engine=eng_lit,
                        node_type=str(comp.config.get("node_type") or "cache.t4g.micro"),
                        num_nodes=num_nodes,
                        multi_az=multi_az,
                        default_ttl_sec=int(str(comp.config.get("default_ttl_sec") or 300)),
                        encryption_at_rest=bool(comp.config.get("at_rest_encryption", True)),
                        encryption_in_transit=bool(comp.config.get("transit_encryption", True)),
                        use_cases=(
                            ["object_cache", "hot_read_offload"]
                            if eng_lit == "memcached"
                            else ["db_query_cache", "shared_session_store"]
                        ),
                        rationale=comp.rationale[:400],
                    )
                )
            elif comp.type == ComponentType.CLOUDFRONT:
                new_layers.append(
                    CacheLayerSpec(
                        component_id=comp.id,
                        layer="cdn_cloudfront",
                        engine="cloudfront",
                        multi_az=True,
                        eviction_policy="ttl_based",
                        default_ttl_sec=int(str(comp.config.get("default_ttl_sec") or 300)),
                        use_cases=["web_edge_cache", "global_edge_tls"],
                        rationale=comp.rationale[:400],
                    )
                )
        has_mem = any(layer.layer == "in_memory_elasticache" for layer in new_layers)
        inv: Literal[
            "ttl_only",
            "write_through_or_event_invalidation",
            "versioned_assets_and_path_invalidation",
            "not_applicable",
        ] = (
            "not_applicable"
            if not new_layers
            else (
                "write_through_or_event_invalidation"
                if has_mem
                else "versioned_assets_and_path_invalidation"
            )
        )
        rationale_txt = updated_caching.decision_rationale
        if not new_layers and updated_caching.enabled:
            rationale_txt = "All caching layers were removed during architecture editing."
        elif new_layers and not updated_caching.enabled:
            rationale_txt = (
                "Caching layer(s) added during architecture editing to reduce latency "
                "and offload origin."
            )
        updated_caching = CachingDesign(
            enabled=bool(new_layers),
            decision_rationale=rationale_txt[:500],
            layers=new_layers,
            invalidation_strategy=inv,
            cache_aside_notes=updated_caching.cache_aside_notes if new_layers else [],
        )

    updated_storage_mem = plan.storage_and_memory
    if updated_storage_mem is not None:
        new_vols: list[StorageVolumeSpec] = []
        seen_vol_keys: set[tuple[str, str]] = set()
        for vol in updated_storage_mem.volumes:
            if vol.component_id not in known:
                continue
            comp = comp_map[vol.component_id]
            new_size = vol.size_gb
            new_enc = vol.encrypted
            if vol.storage_kind == "rds_gp3":
                new_size = int(str(comp.config.get("storage_gb") or vol.size_gb))
                new_enc = bool(comp.config.get("storage_encrypted", vol.encrypted))
            elif vol.storage_kind in {"s3_object", "efs_shared"}:
                new_size = int(str(comp.config.get("storage_gb") or vol.size_gb))
                if vol.storage_kind == "efs_shared":
                    new_enc = bool(comp.config.get("encrypted", vol.encrypted))
            elif vol.storage_kind == "fargate_ephemeral":
                new_size = int(str(comp.config.get("ephemeral_storage_gb") or vol.size_gb))
            elif vol.storage_kind == "ebs_gp3":
                new_size = int(str(comp.config.get("root_volume_size_gb") or vol.size_gb))
                new_enc = bool(comp.config.get("root_volume_encrypted", vol.encrypted))
            seen_vol_keys.add((vol.component_id, vol.storage_kind))
            new_vols.append(vol.model_copy(update={"size_gb": new_size, "encrypted": new_enc}))

        for comp in new_components:
            if comp.type == ComponentType.EFS and (comp.id, "efs_shared") not in seen_vol_keys:
                new_vols.append(
                    StorageVolumeSpec(
                        component_id=comp.id,
                        storage_kind="efs_shared",
                        mount_or_purpose="/mnt/efs shared POSIX filesystem across tasks",
                        size_gb=int(str(comp.config.get("storage_gb") or 20)),
                        encrypted=bool(comp.config.get("encrypted", True)),
                        shared_across_instances=True,
                        durability="persistent",
                        rationale=comp.rationale[:400],
                    )
                )
            elif comp.type == ComponentType.S3 and (comp.id, "s3_object") not in seen_vol_keys:
                new_vols.append(
                    StorageVolumeSpec(
                        component_id=comp.id,
                        storage_kind="s3_object",
                        mount_or_purpose="Durable object storage",
                        size_gb=int(str(comp.config.get("storage_gb") or 20)),
                        encrypted=True,
                        shared_across_instances=True,
                        durability="persistent",
                        rationale=comp.rationale[:400],
                    )
                )

        new_mems: list[MemorySizingSpec] = []
        seen_mem_ids: set[str] = set()
        for mem in updated_storage_mem.memory_profiles:
            if mem.component_id not in known:
                continue
            comp = comp_map[mem.component_id]
            seen_mem_ids.add(mem.component_id)
            alloc = mem.allocated_memory_mib
            if mem.compute_kind == "ecs_fargate" and comp.config.get("memory") is not None:
                alloc = int(str(comp.config["memory"]))
            elif mem.compute_kind == "lambda" and comp.config.get("memory_mb") is not None:
                alloc = int(str(comp.config["memory_mb"]))
            elif mem.compute_kind == "ec2" and comp.config.get("memory_mib") is not None:
                alloc = int(str(comp.config["memory_mib"]))
            new_mems.append(mem.model_copy(update={"allocated_memory_mib": alloc}))

        for comp in new_components:
            if comp.id in seen_mem_ids:
                continue
            if comp.type == ComponentType.EC2:
                new_mems.append(
                    MemorySizingSpec(
                        component_id=comp.id,
                        compute_kind="ec2",
                        allocated_memory_mib=int(str(comp.config.get("memory_mib") or 1024)),
                        cpu_units_or_vcpu=str(comp.config.get("instance_type") or "t4g.micro"),
                        oom_headroom_note="Leave >=25% host RAM free for OS and Nginx.",
                        swap_policy="ec2_zram_or_swap_optional",
                        rationale=comp.rationale[:400],
                    )
                )

        updated_storage_mem = updated_storage_mem.model_copy(
            update={
                "volumes": new_vols,
                "memory_profiles": new_mems,
                "summary": (
                    f"Configured {len(new_vols)} storage volume(s) and {len(new_mems)} memory "
                    f"profile(s); {len(updated_storage_mem.local_disk_warnings)} "
                    "local-disk warning(s)."
                )[:500],
            }
        )

    updated_manager = plan.deployment_manager
    if updated_manager is not None:
        valid_alarms = [
            alarm for alarm in updated_manager.rollout_alarms if alarm.component_id in known
        ]
        if not valid_alarms:
            updated_manager = None
        else:
            has_rb = any(a.triggers_rollback for a in valid_alarms)
            updated_manager = updated_manager.model_copy(
                update={
                    "rollout_alarms": valid_alarms,
                    "alarm_rollback_enabled": updated_manager.alarm_rollback_enabled and has_rb,
                }
            )

    updated_plan = plan.model_copy(
        update={
            "components": new_components,
            "cost": new_cost,
            "topology": updated_topology,
            "deployment_safety": updated_safety,
            "caching": updated_caching,
            "storage_and_memory": updated_storage_mem,
            "deployment_manager": updated_manager,
        }
    )
    return updated_plan, applied, conflicts, diff


def edit_architecture_turn(
    plan: ArchitecturePlan,
    *,
    chat_message: str | None = None,
    canvas_events: list[CanvasEvent] = (),  # type: ignore[assignment]
    llm: LLMGateway | None = None,
    use_sam: bool = False,
) -> EditSessionResult:
    """Execute one Phase 3 editing turn: parse chat + merge canvas + regenerate & validate YAML."""
    chat_ops: list[EditOperation] = []
    if chat_message and chat_message.strip():
        intent = parse_chat_edits(chat_message, plan, llm=llm, base_seq=1)
        chat_ops = intent.operations

    updated_plan, applied, conflicts, diff = apply_edits_and_merge(
        plan,
        chat_ops=chat_ops,
        canvas_events=list(canvas_events),
    )
    if applied:
        policies = retrieve_policies(
            updated_plan.components,
            workload_profile=updated_plan.workload_profile,
            query=chat_message,
            top_k=1,
        )
        for p in policies:
            diff.append(f"Policy [{p.policy_id}] ({p.source_ref}): {p.guidance}")
    template_yaml = generate_cfn_template(updated_plan, use_sam=use_sam)
    validation = validate_cfn_template(template_yaml)
    return EditSessionResult(
        plan=updated_plan,
        applied_ops=applied,
        conflicts=conflicts,
        diff_summary=diff,
        template_yaml=template_yaml,
        template_validation=validation,
    )
