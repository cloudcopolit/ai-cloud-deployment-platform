"""Phase 2 six-view multi-graph builder backed by NetworkX."""

from __future__ import annotations

import networkx as nx

from cloudpilot_ai.models.cir import CloudPilotIR
from cloudpilot_ai.models.graphs import (
    ArchitectureGraphs,
    GraphEdge,
    GraphLayer,
    GraphNode,
    TypedGraph,
)
from cloudpilot_ai.ontology import EpistemicStatus

_PUBLIC_AWS_TYPES = {
    "aws_lb",
    "aws_alb",
    "aws_cloudfront_distribution",
    "aws_api_gateway_rest_api",
    "aws_apigatewayv2_api",
    "aws_internet_gateway",
    "AWS::ElasticLoadBalancingV2::LoadBalancer",
    "AWS::CloudFront::Distribution",
    "AWS::ApiGateway::RestApi",
}

_DATA_AWS_TYPES = {
    "aws_db_instance",
    "aws_rds_cluster",
    "aws_elasticache_cluster",
    "aws_dynamodb_table",
    "aws_s3_bucket",
    "AWS::RDS::DBInstance",
    "AWS::DynamoDB::Table",
    "AWS::S3::Bucket",
}


def _add_node(g: TypedGraph, node: GraphNode, seen: set[str]) -> None:
    if node.id not in seen:
        seen.add(node.id)
        g.nodes.append(node)


def _detect_cycles(edges: list[GraphEdge]) -> list[str]:
    dg = nx.DiGraph()
    for e in edges:
        dg.add_edge(e.source, e.target)
    anomalies: list[str] = []
    for cycle in nx.simple_cycles(dg):
        anomalies.append(f"circular_dependency: {' -> '.join(cycle)}")
    return anomalies[:20]


def build_graphs(cir: CloudPilotIR) -> ArchitectureGraphs:
    """Construct all 6 architectural graphs with typed evidence edges from CloudPilotIR."""
    graphs = ArchitectureGraphs()

    # 1. Source-code dependency graph
    src_seen: set[str] = set()
    for svc in cir.services:
        _add_node(
            graphs.source_dependency,
            GraphNode(
                id=svc.id,
                label=svc.name,
                kind=svc.service_type.value if svc.service_type else "service",
                layer=GraphLayer.SOURCE_DEPENDENCY,
            ),
            src_seen,
        )
        for dep in svc.internal_deps[:20]:
            dep_id = f"pkg:{dep}"
            _add_node(
                graphs.source_dependency,
                GraphNode(
                    id=dep_id,
                    label=dep,
                    kind="dependency",
                    layer=GraphLayer.SOURCE_DEPENDENCY,
                ),
                src_seen,
            )
            graphs.source_dependency.edges.append(
                GraphEdge(
                    source=svc.id,
                    target=dep_id,
                    relationship_type="depends_on_package",
                    evidence_source="manifest",
                    evidence_location=svc.root,
                    epistemic_status=EpistemicStatus.FACT_DIRECT,
                )
            )

    # 2. Runtime service communication graph
    comm_seen: set[str] = set()
    by_compose = {s.compose_service: s for s in cir.services if s.compose_service}
    for svc in cir.services:
        _add_node(
            graphs.runtime_communication,
            GraphNode(
                id=svc.id,
                label=svc.name,
                kind=svc.service_type.value if svc.service_type else "service",
                layer=GraphLayer.RUNTIME_COMMUNICATION,
            ),
            comm_seen,
        )
        for dep_name in svc.compose_depends_on:
            target = by_compose.get(dep_name)
            tid = target.id if target else f"ext:{dep_name}"
            _add_node(
                graphs.runtime_communication,
                GraphNode(
                    id=tid,
                    label=dep_name,
                    kind="service_or_store",
                    layer=GraphLayer.RUNTIME_COMMUNICATION,
                ),
                comm_seen,
            )
            graphs.runtime_communication.edges.append(
                GraphEdge(
                    source=svc.id,
                    target=tid,
                    relationship_type="depends_on_runtime",
                    evidence_source="docker_compose",
                    evidence_location=svc.compose_service or svc.root,
                    epistemic_status=EpistemicStatus.FACT_DIRECT,
                )
            )
        for ds in svc.data_store_refs:
            ds_id = f"datastore:{ds}"
            _add_node(
                graphs.runtime_communication,
                GraphNode(
                    id=ds_id,
                    label=ds,
                    kind="datastore",
                    layer=GraphLayer.RUNTIME_COMMUNICATION,
                ),
                comm_seen,
            )
            graphs.runtime_communication.edges.append(
                GraphEdge(
                    source=svc.id,
                    target=ds_id,
                    relationship_type="uses_datastore",
                    evidence_source="static_detector",
                    evidence_location=svc.root,
                    epistemic_status=EpistemicStatus.FACT_STATIC_INFERRED,
                )
            )

    # 3. Deployment, 4. Network, 5. Cloud Infra, and 6. Security Trust Boundary graphs
    dep_seen: set[str] = set()
    net_seen: set[str] = set()
    cloud_seen: set[str] = set()
    trust_seen: set[str] = set()

    by_tf_ref: dict[str, str] = {}
    by_logical: dict[str, str] = {}
    for res in cir.iac_resources:
        if res.iac_source == "terraform":
            by_tf_ref[f"{res.resource_type}.{res.logical_name}"] = res.id
        by_logical[res.logical_name] = res.id

        _add_node(
            graphs.deployment_dependency,
            GraphNode(
                id=res.id,
                label=res.logical_name,
                kind=res.resource_type,
                layer=GraphLayer.DEPLOYMENT_DEPENDENCY,
            ),
            dep_seen,
        )
        _add_node(
            graphs.cloud_infrastructure,
            GraphNode(
                id=res.id,
                label=res.logical_name,
                kind=res.resource_type,
                layer=GraphLayer.CLOUD_INFRASTRUCTURE,
            ),
            cloud_seen,
        )

        zone = "PRIVATE_APP_SUBNET"
        if res.resource_type in _PUBLIC_AWS_TYPES or res.resource_type in {"Ingress", "Gateway"}:
            zone = "DMZ_PUBLIC_SUBNET"
        elif res.resource_type in _DATA_AWS_TYPES:
            zone = "ISOLATED_DATA_SUBNET"
        elif res.resource_type in {"aws_iam_role", "aws_iam_policy", "AWS::IAM::Role"}:
            zone = "IAM_EXECUTION_BOUNDARY"

        _add_node(
            graphs.security_trust_boundary,
            GraphNode(
                id=res.id,
                label=res.logical_name,
                kind=res.resource_type,
                layer=GraphLayer.SECURITY_TRUST_BOUNDARY,
                trust_zone=zone,
            ),
            trust_seen,
        )

    for res in cir.iac_resources:
        targets: list[tuple[str, str]] = []
        for dep in res.depends_on:
            tid = by_tf_ref.get(dep) or by_logical.get(dep) or f"compose:{dep}"
            targets.append((tid, "explicit_depends_on"))
        for ref in res.references:
            prefix = ".".join(ref.split(".")[:2]) if "." in ref else ref
            ref_tid = by_tf_ref.get(prefix) or by_logical.get(ref)
            if ref_tid and ref_tid != res.id:
                targets.append((ref_tid, "references"))
            elif "." in ref and not ref.startswith(("var.", "local.", "data.", "AWS::")):
                graphs.deployment_dependency.anomalies.append(
                    f"missing_reference: {res.id} references unknown {ref}"
                )

        for tid, rel in targets:
            if tid not in dep_seen:
                continue
            graphs.deployment_dependency.edges.append(
                GraphEdge(
                    source=res.id,
                    target=tid,
                    relationship_type=rel,
                    evidence_source=res.iac_source,
                    evidence_location=res.file_path,
                    epistemic_status=EpistemicStatus.FACT_DIRECT,
                )
            )
            graphs.cloud_infrastructure.edges.append(
                GraphEdge(
                    source=res.id,
                    target=tid,
                    relationship_type=rel,
                    evidence_source=res.iac_source,
                    evidence_location=res.file_path,
                    epistemic_status=EpistemicStatus.FACT_DIRECT,
                )
            )
            graphs.security_trust_boundary.edges.append(
                GraphEdge(
                    source=res.id,
                    target=tid,
                    relationship_type=f"boundary_{rel}",
                    evidence_source=res.iac_source,
                    evidence_location=res.file_path,
                    epistemic_status=EpistemicStatus.FACT_STATIC_INFERRED,
                )
            )

    # Network connectivity graph: Internet -> LBs / Ingress / SGs -> Services
    _add_node(
        graphs.network_connectivity,
        GraphNode(
            id="net:internet",
            label="0.0.0.0/0",
            kind="internet",
            layer=GraphLayer.NETWORK_CONNECTIVITY,
            trust_zone="PUBLIC_INTERNET",
        ),
        net_seen,
    )
    for res in cir.iac_resources:
        if res.resource_type in _PUBLIC_AWS_TYPES or res.resource_type in {
            "aws_security_group",
            "aws_vpc",
            "aws_subnet",
            "Service",
            "Ingress",
        }:
            _add_node(
                graphs.network_connectivity,
                GraphNode(
                    id=res.id,
                    label=res.logical_name,
                    kind=res.resource_type,
                    layer=GraphLayer.NETWORK_CONNECTIVITY,
                ),
                net_seen,
            )
            if res.resource_type in _PUBLIC_AWS_TYPES or res.resource_type == "Ingress":
                graphs.network_connectivity.edges.append(
                    GraphEdge(
                        source="net:internet",
                        target=res.id,
                        relationship_type="public_ingress",
                        evidence_source=res.iac_source,
                        evidence_location=res.file_path,
                        epistemic_status=EpistemicStatus.FACT_STATIC_INFERRED,
                    )
                )

    graphs.deployment_dependency.anomalies.extend(
        _detect_cycles(graphs.deployment_dependency.edges)
    )
    graphs.runtime_communication.anomalies.extend(
        _detect_cycles(graphs.runtime_communication.edges)
    )
    return graphs
