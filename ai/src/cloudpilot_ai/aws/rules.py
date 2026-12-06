"""Deterministic AWS-first static analysis rules (Phase 4: Arch, Net, IAM, Rel, Cost, Comp)."""

from __future__ import annotations

import contextlib
import hashlib
import ipaddress
import json
from typing import Any

from cloudpilot_ai.intelligence.security import SENSITIVE_KEY
from cloudpilot_ai.models.cir import CloudPilotIR, IaCResource
from cloudpilot_ai.models.findings import (
    DiagnosticFinding,
    DiagnosticSeverity,
    SourceLocation,
)
from cloudpilot_ai.models.graphs import ArchitectureGraphs
from cloudpilot_ai.ontology import EpistemicStatus

_ADMIN_AND_DB_PORTS = {22, 3389, 5432, 3306, 6379, 27017, 9200}

_FARGATE_VALID_MEMORY: dict[int, set[int]] = {
    256: {512, 1024, 2048},
    512: {1024, 2048, 3072, 4096},
    1024: {2048, 3072, 4096, 5120, 6144, 7168, 8192},
    2048: set(range(4096, 16385, 1024)),
    4096: set(range(8192, 30721, 1024)),
}

_DEPRECATED_LAMBDA_RUNTIMES = {
    "python2.7",
    "python3.6",
    "python3.7",
    "python3.8",
    "nodejs10.x",
    "nodejs12.x",
    "nodejs14.x",
    "nodejs16.x",
    "ruby2.5",
    "ruby2.7",
    "dotnetcore2.1",
    "dotnetcore3.1",
    "dotnet6",
    "go1.x",
}


def _fid(rule_id: str, *parts: str) -> str:
    digest = hashlib.sha256(":".join((rule_id, *parts)).encode("utf-8")).hexdigest()[:10]
    return f"{rule_id}-{digest}"


def _loc(res: IaCResource, attr: str | None = None) -> SourceLocation:
    return SourceLocation(
        file_path=res.file_path,
        line_start=res.line_start,
        line_end=res.line_end,
        resource_type=res.resource_type,
        resource_id=res.id,
        attribute_path=attr,
    )


def _iter_statements(policy_obj: Any) -> list[dict[str, Any]]:
    if isinstance(policy_obj, str):
        try:
            policy_obj = json.loads(policy_obj)
        except ValueError:
            return []
    if isinstance(policy_obj, dict):
        stmts = policy_obj.get("Statement") or policy_obj.get("statement") or []
        return [s for s in stmts if isinstance(s, dict)] if isinstance(stmts, list) else []
    return []


def evaluate_aws_rules(cir: CloudPilotIR, graphs: ArchitectureGraphs) -> list[DiagnosticFinding]:
    """Run all deterministic AWS checks across the normalized CIR and 6-view graphs."""
    findings: list[DiagnosticFinding] = []
    resources = cir.iac_resources

    # ─── 1. Architecture Rules (Missing Refs, Cycles, AZ Cardinality) ───
    for anom in graphs.deployment_dependency.anomalies:
        if anom.startswith("missing_reference:"):
            findings.append(
                DiagnosticFinding(
                    finding_id=_fid("CP-AWS-ARCH-001", anom),
                    rule_id="CP-AWS-ARCH-001",
                    title="Missing IaC resource reference",
                    category="architecture",
                    severity=DiagnosticSeverity.BLOCKER,
                    description=anom,
                    analysis_method="graph_analysis",
                    verification_status=EpistemicStatus.FACT_STATIC_INFERRED,
                    remediation="Define the referenced resource or fix the logical identifier.",
                )
            )
        elif anom.startswith("circular_dependency:"):
            findings.append(
                DiagnosticFinding(
                    finding_id=_fid("CP-AWS-ARCH-002", anom),
                    rule_id="CP-AWS-ARCH-002",
                    title="Circular deployment dependency",
                    category="architecture",
                    severity=DiagnosticSeverity.BLOCKER,
                    description=anom,
                    analysis_method="graph_analysis",
                    verification_status=EpistemicStatus.FACT_STATIC_INFERRED,
                    remediation=(
                        "Break the cycle by extracting an intermediate resource "
                        "or removing depends_on."
                    ),
                )
            )

    for res in resources:
        if res.resource_type in {"aws_lb", "aws_alb"}:
            subnets = res.attributes.get("subnets")
            if isinstance(subnets, list) and len(subnets) < 2:
                findings.append(
                    DiagnosticFinding(
                        finding_id=_fid("CP-AWS-ARCH-005", res.id),
                        rule_id="CP-AWS-ARCH-005",
                        title="Application Load Balancer has fewer than 2 subnets",
                        category="architecture",
                        severity=DiagnosticSeverity.BLOCKER,
                        description=(
                            f"{res.id} declares {len(subnets)} subnet(s); "
                            "AWS ALB requires at least 2 AZs."
                        ),
                        affected_components=[res.id],
                        locations=[_loc(res, "subnets")],
                        analysis_method="deterministic_rule",
                        verification_status=EpistemicStatus.FACT_DIRECT,
                        remediation="Attach at least two subnets in distinct Availability Zones.",
                    )
                )
        elif res.resource_type == "aws_db_subnet_group":
            subnets = res.attributes.get("subnet_ids")
            if isinstance(subnets, list) and len(subnets) < 2:
                findings.append(
                    DiagnosticFinding(
                        finding_id=_fid("CP-AWS-ARCH-004", res.id),
                        rule_id="CP-AWS-ARCH-004",
                        title="RDS DB subnet group has fewer than 2 subnets",
                        category="architecture",
                        severity=DiagnosticSeverity.BLOCKER,
                        description=(
                            f"{res.id} declares {len(subnets)} subnet(s); RDS requires >=2 AZs."
                        ),
                        affected_components=[res.id],
                        locations=[_loc(res, "subnet_ids")],
                        analysis_method="deterministic_rule",
                        verification_status=EpistemicStatus.FACT_DIRECT,
                        remediation="Include subnets from at least two Availability Zones.",
                    )
                )

    # ─── 2. Networking Rules (CIDR math, Private ECS pull, SG 0.0.0.0/0, RDS public) ───
    vpcs = [r for r in resources if r.resource_type == "aws_vpc"]
    subnets = [r for r in resources if r.resource_type == "aws_subnet"]
    parsed_subnets: list[tuple[IaCResource, ipaddress.IPv4Network | ipaddress.IPv6Network]] = []
    vpc_cidrs = []
    for v in vpcs:
        cidr = v.attributes.get("cidr_block")
        if isinstance(cidr, str):
            with contextlib.suppress(ValueError):
                vpc_cidrs.append((v, ipaddress.ip_network(cidr, strict=False)))
    for sub in subnets:
        cidr = sub.attributes.get("cidr_block")
        if isinstance(cidr, str):
            try:
                net = ipaddress.ip_network(cidr, strict=False)
                parsed_subnets.append((sub, net))
                if vpc_cidrs and not any(
                    net.version == vn.version and net.subnet_of(vn)  # type: ignore[arg-type]
                    for _, vn in vpc_cidrs
                ):
                    findings.append(
                        DiagnosticFinding(
                            finding_id=_fid("CP-AWS-NET-001", sub.id),
                            rule_id="CP-AWS-NET-001",
                            title="Subnet CIDR outside VPC CIDR",
                            category="networking",
                            severity=DiagnosticSeverity.BLOCKER,
                            description=f"{sub.id} CIDR {cidr} is outside declared VPC CIDR(s).",
                            affected_components=[sub.id],
                            locations=[_loc(sub, "cidr_block")],
                            analysis_method="deterministic_rule",
                            verification_status=EpistemicStatus.FACT_STATIC_INFERRED,
                            remediation=(
                                "Choose a non-overlapping subnet CIDR within the VPC block."
                            ),
                        )
                    )
            except ValueError:
                pass
    for i, (s1, n1) in enumerate(parsed_subnets):
        for s2, n2 in parsed_subnets[i + 1 :]:
            if n1.version == n2.version and n1.overlaps(n2):  # type: ignore[arg-type]
                findings.append(
                    DiagnosticFinding(
                        finding_id=_fid("CP-AWS-NET-001", s1.id, s2.id),
                        rule_id="CP-AWS-NET-001",
                        title="Overlapping subnet CIDRs",
                        category="networking",
                        severity=DiagnosticSeverity.BLOCKER,
                        description=f"Subnets {s1.id} ({n1}) and {s2.id} ({n2}) overlap.",
                        affected_components=[s1.id, s2.id],
                        locations=[_loc(s1, "cidr_block"), _loc(s2, "cidr_block")],
                        analysis_method="deterministic_rule",
                        verification_status=EpistemicStatus.FACT_STATIC_INFERRED,
                        remediation="Assign disjoint CIDR blocks to each subnet.",
                    )
                )

    has_nat_or_igw = any(
        r.resource_type in {"aws_nat_gateway", "AWS::EC2::NatGateway"} for r in resources
    )
    has_ecr_vpce = any(
        r.resource_type == "aws_vpc_endpoint"
        and "ecr" in str(r.attributes.get("service_name") or "").lower()
        for r in resources
    )
    for res in resources:
        if res.resource_type == "aws_ecs_service":
            nc_list = res.attributes.get("network_configuration") or []
            nc = nc_list[0] if isinstance(nc_list, list) and nc_list else nc_list
            if (
                isinstance(nc, dict)
                and nc.get("assign_public_ip") is False
                and not has_nat_or_igw
                and not has_ecr_vpce
            ):
                findings.append(
                    DiagnosticFinding(
                        finding_id=_fid("CP-AWS-NET-003", res.id),
                        rule_id="CP-AWS-NET-003",
                        title="Private ECS task lacks NAT Gateway or ECR VPC endpoints",
                        category="networking",
                        severity=DiagnosticSeverity.BLOCKER,
                        description=(
                            f"{res.id} sets assign_public_ip=false without a NAT Gateway or "
                            "ECR/S3 VPC endpoints, causing CannotPullContainerError at deploy."
                        ),
                        affected_components=[res.id],
                        locations=[_loc(res, "network_configuration")],
                        analysis_method="deterministic_rule",
                        verification_status=EpistemicStatus.FACT_STATIC_INFERRED,
                        remediation=(
                            "Add a NAT Gateway or ECR/S3/Logs VPC endpoints, "
                            "or run in public subnets."
                        ),
                    )
                )
        elif res.resource_type == "aws_security_group":
            for ing in res.attributes.get("ingress") or []:
                if not isinstance(ing, dict):
                    continue
                cidrs = ing.get("cidr_blocks") or []
                fp = ing.get("from_port")
                tp = ing.get("to_port")
                if (
                    isinstance(cidrs, list)
                    and "0.0.0.0/0" in cidrs
                    and isinstance(fp, int)
                    and isinstance(tp, int)
                ):
                    exposed = [p for p in _ADMIN_AND_DB_PORTS if fp <= p <= tp]
                    if exposed:
                        findings.append(
                            DiagnosticFinding(
                                finding_id=_fid("CP-AWS-NET-004", res.id, str(exposed[0])),
                                rule_id="CP-AWS-NET-004",
                                title="Sensitive port exposed to 0.0.0.0/0",
                                category="networking",
                                severity=DiagnosticSeverity.BLOCKER,
                                description=f"{res.id} exposes port(s) {exposed} to 0.0.0.0/0.",
                                affected_components=[res.id],
                                locations=[_loc(res, "ingress")],
                                analysis_method="deterministic_rule",
                                verification_status=EpistemicStatus.FACT_DIRECT,
                                remediation=(
                                    "Restrict ingress CIDR or reference an upstream Security Group."
                                ),
                            )
                        )
        elif res.resource_type in {"aws_db_instance", "AWS::RDS::DBInstance"}:
            pub = res.attributes.get("publicly_accessible")
            if pub is None:
                pub = res.attributes.get("PubliclyAccessible")
            if pub is True:
                findings.append(
                    DiagnosticFinding(
                        finding_id=_fid("CP-AWS-NET-007", res.id),
                        rule_id="CP-AWS-NET-007",
                        title="RDS instance is publicly accessible",
                        category="networking",
                        severity=DiagnosticSeverity.BLOCKER,
                        description=f"{res.id} sets publicly_accessible=true.",
                        affected_components=[res.id],
                        locations=[_loc(res, "publicly_accessible")],
                        analysis_method="deterministic_rule",
                        verification_status=EpistemicStatus.FACT_DIRECT,
                        remediation=(
                            "Set publicly_accessible = false and place RDS in private subnets."
                        ),
                    )
                )

    # ─── 3. IAM & Security Rules ───
    pab_buckets = {
        str(r.attributes.get("bucket") or "")
        for r in resources
        if r.resource_type == "aws_s3_bucket_public_access_block"
    }
    for res in resources:
        if res.resource_type in {
            "aws_iam_policy",
            "aws_iam_role_policy",
            "AWS::IAM::Policy",
            "AWS::IAM::ManagedPolicy",
        }:
            pol = res.attributes.get("policy") or res.attributes.get("PolicyDocument")
            for stmt in _iter_statements(pol):
                effect = stmt.get("Effect", "Allow")
                act = stmt.get("Action")
                rsrc = stmt.get("Resource")
                if effect == "Allow" and act in ("*", ["*"]) and rsrc in ("*", ["*"]):
                    findings.append(
                        DiagnosticFinding(
                            finding_id=_fid("CP-AWS-SEC-002", res.id),
                            rule_id="CP-AWS-SEC-002",
                            title="Wildcard IAM policy (*:*)",
                            category="iam_security",
                            severity=DiagnosticSeverity.BLOCKER,
                            description=f"{res.id} grants Action='*' on Resource='*'.",
                            affected_components=[res.id],
                            locations=[_loc(res, "policy")],
                            analysis_method="deterministic_rule",
                            verification_status=EpistemicStatus.FACT_DIRECT,
                            remediation="Scope IAM actions and resource ARNs to least privilege.",
                        )
                    )
        elif res.resource_type in {"aws_iam_role", "AWS::IAM::Role"}:
            trust = res.attributes.get("assume_role_policy") or res.attributes.get(
                "AssumeRolePolicyDocument"
            )
            for stmt in _iter_statements(trust):
                princ = stmt.get("Principal")
                cond = stmt.get("Condition")
                if (
                    princ == "*" or (isinstance(princ, dict) and princ.get("AWS") == "*")
                ) and not cond:
                    findings.append(
                        DiagnosticFinding(
                            finding_id=_fid("CP-AWS-SEC-003", res.id),
                            rule_id="CP-AWS-SEC-003",
                            title="Overly permissive IAM trust policy",
                            category="iam_security",
                            severity=DiagnosticSeverity.BLOCKER,
                            description=f"{res.id} allows Principal '*' without a Condition.",
                            affected_components=[res.id],
                            locations=[_loc(res, "assume_role_policy")],
                            analysis_method="deterministic_rule",
                            verification_status=EpistemicStatus.FACT_DIRECT,
                            remediation=(
                                "Restrict Principal to specific service/account "
                                "and require sts:ExternalId."
                            ),
                        )
                    )
        elif res.resource_type == "aws_s3_bucket":
            has_pab = any(res.logical_name in b or res.id in b for b in pab_buckets)
            if not has_pab and res.attributes.get("acl") == "public-read":
                findings.append(
                    DiagnosticFinding(
                        finding_id=_fid("CP-AWS-SEC-004", res.id),
                        rule_id="CP-AWS-SEC-004",
                        title="Public S3 bucket without public access block",
                        category="iam_security",
                        severity=DiagnosticSeverity.BLOCKER,
                        description=f"{res.id} sets acl='public-read' with no Public Access Block.",
                        affected_components=[res.id],
                        locations=[_loc(res, "acl")],
                        analysis_method="deterministic_rule",
                        verification_status=EpistemicStatus.FACT_DIRECT,
                        remediation=(
                            "Attach aws_s3_bucket_public_access_block and remove public ACL."
                        ),
                    )
                )
        elif res.resource_type in {"aws_db_instance", "AWS::RDS::DBInstance"}:
            enc = res.attributes.get("storage_encrypted")
            if enc is None:
                enc = res.attributes.get("StorageEncrypted")
            if enc is False:
                findings.append(
                    DiagnosticFinding(
                        finding_id=_fid("CP-AWS-SEC-005", res.id),
                        rule_id="CP-AWS-SEC-005",
                        title="Unencrypted RDS storage",
                        category="iam_security",
                        severity=DiagnosticSeverity.HIGH,
                        description=f"{res.id} explicitly sets storage_encrypted=false.",
                        affected_components=[res.id],
                        locations=[_loc(res, "storage_encrypted")],
                        analysis_method="deterministic_rule",
                        verification_status=EpistemicStatus.FACT_DIRECT,
                        remediation="Enable storage_encrypted = true.",
                    )
                )
        elif res.resource_type == "aws_instance":
            mo = res.attributes.get("metadata_options")
            tokens = None
            if isinstance(mo, list) and mo and isinstance(mo[0], dict):
                tokens = mo[0].get("http_tokens")
            elif isinstance(mo, dict):
                tokens = mo.get("http_tokens")
            if tokens != "required":
                findings.append(
                    DiagnosticFinding(
                        finding_id=_fid("CP-AWS-SEC-008", res.id),
                        rule_id="CP-AWS-SEC-008",
                        title="EC2 instance does not enforce IMDSv2",
                        category="iam_security",
                        severity=DiagnosticSeverity.WARNING,
                        description=(
                            f"{res.id} does not enforce metadata_options.http_tokens='required'."
                        ),
                        affected_components=[res.id],
                        locations=[_loc(res, "metadata_options")],
                        analysis_method="deterministic_rule",
                        verification_status=EpistemicStatus.FACT_DIRECT,
                        remediation='Set metadata_options { http_tokens = "required" }.',
                    )
                )
        elif res.resource_type in {"aws_lambda_function", "AWS::Lambda::Function"}:
            env = res.attributes.get("environment") or res.attributes.get("Environment")
            if isinstance(env, list) and env and isinstance(env[0], dict):
                env = env[0]
            if isinstance(env, dict):
                variables = env.get("variables") or env.get("Variables") or {}
                if isinstance(variables, dict):
                    for k, v in variables.items():
                        if (
                            SENSITIVE_KEY.search(str(k))
                            and isinstance(v, str)
                            and not v.startswith(("aws_", "var.", "${"))
                            and len(v) >= 8
                        ):
                            findings.append(
                                DiagnosticFinding(
                                    finding_id=_fid("CP-AWS-SEC-006", res.id, str(k)),
                                    rule_id="CP-AWS-SEC-006",
                                    title="Plaintext secret in Lambda environment",
                                    category="iam_security",
                                    severity=DiagnosticSeverity.BLOCKER,
                                    description=f"{res.id} sets sensitive env key '{k}' inline.",
                                    affected_components=[res.id],
                                    locations=[_loc(res, f"environment.{k}")],
                                    analysis_method="deterministic_rule",
                                    verification_status=EpistemicStatus.FACT_DIRECT,
                                    remediation=(
                                        "Store secret in Secrets Manager or SSM Parameter Store."
                                    ),
                                )
                            )

    # ─── 4. Reliability, Cost & Compatibility Rules ───
    has_s3_vpce = any(
        r.resource_type == "aws_vpc_endpoint"
        and "s3" in str(r.attributes.get("service_name") or "").lower()
        for r in resources
    )
    nat_count = sum(
        1 for r in resources if r.resource_type in {"aws_nat_gateway", "AWS::EC2::NatGateway"}
    )
    if nat_count > 1 and not has_s3_vpce:
        findings.append(
            DiagnosticFinding(
                finding_id=_fid("CP-AWS-COST-001", str(nat_count)),
                rule_id="CP-AWS-COST-001",
                title="Multiple NAT Gateways without S3 Gateway VPC Endpoint",
                category="cost",
                severity=DiagnosticSeverity.INFO,
                description=(
                    f"{nat_count} NAT Gateways found without an S3 Gateway VPC endpoint "
                    "(data-transfer cost)."
                ),
                analysis_method="deterministic_rule",
                verification_status=EpistemicStatus.FACT_STATIC_INFERRED,
                remediation=(
                    "Add a free S3 Gateway VPC endpoint to avoid NAT data-processing charges."
                ),
            )
        )

    for res in resources:
        if res.resource_type in {"aws_ecs_task_definition", "AWS::ECS::TaskDefinition"}:
            cpu = res.attributes.get("cpu") or res.attributes.get("Cpu")
            mem = res.attributes.get("memory") or res.attributes.get("Memory")
            try:
                cpu_i = int(str(cpu))
                mem_i = int(str(mem))
            except ValueError:
                cpu_i, mem_i = 0, 0
            if cpu_i and mem_i:
                allowed = _FARGATE_VALID_MEMORY.get(cpu_i)
                if allowed is not None and mem_i not in allowed:
                    findings.append(
                        DiagnosticFinding(
                            finding_id=_fid("CP-AWS-COMP-001", res.id),
                            rule_id="CP-AWS-COMP-001",
                            title="Invalid AWS Fargate CPU/Memory combination",
                            category="compatibility",
                            severity=DiagnosticSeverity.BLOCKER,
                            description=(
                                f"{res.id} requests cpu={cpu_i}, memory={mem_i} "
                                "which is invalid on AWS Fargate."
                            ),
                            affected_components=[res.id],
                            locations=[_loc(res, "cpu/memory")],
                            analysis_method="deterministic_rule",
                            verification_status=EpistemicStatus.FACT_DIRECT,
                            remediation=(
                                f"Use a valid memory value for cpu={cpu_i}: "
                                f"{sorted(allowed)[:5]}..."
                            ),
                        )
                    )
        elif res.resource_type in {"aws_lambda_function", "AWS::Lambda::Function"}:
            rt = str(res.attributes.get("runtime") or res.attributes.get("Runtime") or "").lower()
            if rt in _DEPRECATED_LAMBDA_RUNTIMES:
                findings.append(
                    DiagnosticFinding(
                        finding_id=_fid("CP-AWS-COMP-002", res.id, rt),
                        rule_id="CP-AWS-COMP-002",
                        title="Deprecated AWS Lambda runtime",
                        category="compatibility",
                        severity=DiagnosticSeverity.HIGH,
                        description=f"{res.id} uses deprecated runtime '{rt}'.",
                        affected_components=[res.id],
                        locations=[_loc(res, "runtime")],
                        analysis_method="deterministic_rule",
                        verification_status=EpistemicStatus.FACT_DIRECT,
                        remediation=(
                            "Upgrade to a supported runtime (e.g., python3.12, nodejs20.x)."
                        ),
                    )
                )
        elif res.resource_type in {"aws_db_instance", "AWS::RDS::DBInstance"}:
            brp = res.attributes.get("backup_retention_period")
            if brp == 0:
                findings.append(
                    DiagnosticFinding(
                        finding_id=_fid("CP-AWS-REL-002", res.id),
                        rule_id="CP-AWS-REL-002",
                        title="RDS automated backups disabled",
                        category="reliability",
                        severity=DiagnosticSeverity.WARNING,
                        description=f"{res.id} sets backup_retention_period=0.",
                        affected_components=[res.id],
                        locations=[_loc(res, "backup_retention_period")],
                        analysis_method="deterministic_rule",
                        verification_status=EpistemicStatus.FACT_DIRECT,
                        remediation="Set backup_retention_period >= 7 for production databases.",
                    )
                )
        elif res.resource_type in {"aws_sqs_queue", "AWS::SQS::Queue"}:
            if not res.attributes.get("redrive_policy") and not res.attributes.get("RedrivePolicy"):
                findings.append(
                    DiagnosticFinding(
                        finding_id=_fid("CP-AWS-REL-004", res.id),
                        rule_id="CP-AWS-REL-004",
                        title="SQS queue has no dead-letter queue (DLQ)",
                        category="reliability",
                        severity=DiagnosticSeverity.WARNING,
                        description=f"{res.id} defines no redrive_policy for failed messages.",
                        affected_components=[res.id],
                        locations=[_loc(res, "redrive_policy")],
                        analysis_method="deterministic_rule",
                        verification_status=EpistemicStatus.FACT_DIRECT,
                        remediation="Configure a dead-letter queue via redrive_policy.",
                    )
                )
        elif res.resource_type in {"aws_cloudwatch_log_group", "AWS::Logs::LogGroup"}:
            if (
                res.attributes.get("retention_in_days") is None
                and res.attributes.get("RetentionInDays") is None
            ):
                findings.append(
                    DiagnosticFinding(
                        finding_id=_fid("CP-AWS-COST-005", res.id),
                        rule_id="CP-AWS-COST-005",
                        title="CloudWatch Log Group has infinite retention",
                        category="cost",
                        severity=DiagnosticSeverity.INFO,
                        description=f"{res.id} does not set retention_in_days (logs never expire).",
                        affected_components=[res.id],
                        locations=[_loc(res, "retention_in_days")],
                        analysis_method="deterministic_rule",
                        verification_status=EpistemicStatus.FACT_DIRECT,
                        remediation="Set retention_in_days (e.g., 7, 30, or 90 days).",
                    )
                )
        elif res.iac_source == "kubernetes" and res.resource_type in {"Deployment", "StatefulSet"}:
            pod_spec = (res.attributes.get("spec") or {}).get("template", {}).get("spec", {})
            for c in pod_spec.get("containers") or []:
                if isinstance(c, dict) and not c.get("resources"):
                    findings.append(
                        DiagnosticFinding(
                            finding_id=_fid("CP-AWS-REL-006", res.id, str(c.get("name") or "")),
                            rule_id="CP-AWS-REL-006",
                            title="Kubernetes container missing CPU/memory limits",
                            category="reliability",
                            severity=DiagnosticSeverity.WARNING,
                            description=(
                                f"{res.id} container '{c.get('name')}' omits "
                                "resources.requests/limits."
                            ),
                            affected_components=[res.id],
                            locations=[_loc(res, "spec.template.spec.containers.resources")],
                            analysis_method="deterministic_rule",
                            verification_status=EpistemicStatus.FACT_DIRECT,
                            remediation="Define explicit CPU and memory requests and limits.",
                        )
                    )

    return findings
