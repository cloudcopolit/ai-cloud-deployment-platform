"""Phase 3 Port & Protocol Communication Matrix builder."""

from __future__ import annotations

from cloudpilot_ai.models.cir import CloudPilotIR
from cloudpilot_ai.models.communication import (
    CommunicationEdge,
    CommunicationMatrix,
    PortBinding,
)
from cloudpilot_ai.ontology import EpistemicStatus, PortCategory, ProtocolKind

_STORE_PORTS: dict[str, tuple[int, ProtocolKind]] = {
    "postgresql": (5432, ProtocolKind.POSTGRES),
    "mysql": (3306, ProtocolKind.MYSQL),
    "mariadb": (3306, ProtocolKind.MYSQL),
    "mongodb": (27017, ProtocolKind.MONGODB),
    "redis": (6379, ProtocolKind.REDIS),
    "rabbitmq": (5672, ProtocolKind.AMQP),
    "kafka": (9092, ProtocolKind.KAFKA),
}


def build_communication_matrix(cir: CloudPilotIR) -> CommunicationMatrix:
    """Build explicit port bindings and communication edges with reachability & exposure."""
    bindings: list[PortBinding] = []
    edges: list[CommunicationEdge] = []

    grpc_services = {ep.service_id for ep in cir.endpoints if ep.protocol is ProtocolKind.GRPC}

    for svc in cir.services:
        proto = ProtocolKind.GRPC if svc.id in grpc_services else ProtocolKind.HTTP
        if svc.listener_port is not None:
            bindings.append(
                PortBinding(
                    component_id=svc.id,
                    port=svc.listener_port,
                    protocol=proto,
                    category=svc.listener_port_category,
                    file_path=svc.root,
                    epistemic_status=svc.listener_epistemic,
                )
            )
        for exp in svc.docker_expose_ports:
            bindings.append(
                PortBinding(
                    component_id=svc.id,
                    port=exp,
                    protocol=proto,
                    category=PortCategory.DOCKERFILE_EXPOSE,
                    file_path=svc.dockerfile or svc.root,
                    epistemic_status=EpistemicStatus.FACT_DIRECT,
                )
            )
        for hp in svc.compose_host_ports:
            bindings.append(
                PortBinding(
                    component_id=svc.id,
                    port=hp,
                    protocol=proto,
                    category=PortCategory.HOST_PUBLISHED,
                    host_binding="0.0.0.0",  # noqa: S104
                    file_path="docker-compose",
                    epistemic_status=EpistemicStatus.FACT_DIRECT,
                )
            )
        for cp in svc.compose_container_ports:
            bindings.append(
                PortBinding(
                    component_id=svc.id,
                    port=cp,
                    protocol=proto,
                    category=PortCategory.CONTAINER_TARGET,
                    file_path="docker-compose",
                    epistemic_status=EpistemicStatus.FACT_DIRECT,
                )
            )
        for kp in svc.k8s_container_ports:
            bindings.append(
                PortBinding(
                    component_id=svc.id,
                    port=kp,
                    protocol=proto,
                    category=PortCategory.CONTAINER_TARGET,
                    file_path=svc.k8s_workload or svc.root,
                    epistemic_status=EpistemicStatus.FACT_DIRECT,
                )
            )

        # Service -> DataStore edges
        for ds in svc.data_store_refs:
            default_port, ds_proto = _STORE_PORTS.get(ds, (None, ProtocolKind.TCP))
            edges.append(
                CommunicationEdge(
                    source_service=svc.name,
                    destination_service=ds,
                    protocol=ds_proto,
                    port=default_port,
                    direction="east_west",
                    config_source="static_detector",
                    evidence_location=svc.root,
                    expected_reachability="internal_only",
                    validation_status=EpistemicStatus.REQUIRES_RUNTIME_VALIDATION,
                )
            )

        # Service -> External URL edges
        for url in svc.external_urls:
            proto_u = ProtocolKind.HTTPS if url.startswith("https://") else ProtocolKind.HTTP
            edges.append(
                CommunicationEdge(
                    source_service=svc.name,
                    destination_service=url,
                    protocol=proto_u,
                    direction="egress",
                    config_source="env_or_config",
                    evidence_location=svc.root,
                    expected_reachability="unknown",
                    validation_status=EpistemicStatus.REQUIRES_RUNTIME_VALIDATION,
                )
            )

    # IaC Load Balancers, K8s Services, Security Groups
    for res in cir.iac_resources:
        if res.resource_type in {"aws_lb_listener", "aws_alb_listener"}:
            port = res.attributes.get("port")
            proto_str = str(res.attributes.get("protocol") or "HTTP").lower()
            proto = ProtocolKind.HTTPS if proto_str == "https" else ProtocolKind.HTTP
            if isinstance(port, int) and 0 < port < 65536:
                bindings.append(
                    PortBinding(
                        component_id=res.id,
                        port=port,
                        protocol=proto,
                        category=PortCategory.LB_LISTENER,
                        file_path=res.file_path,
                        line=res.line_start,
                        epistemic_status=EpistemicStatus.FACT_DIRECT,
                    )
                )
        elif res.resource_type in {"aws_lb_target_group", "aws_alb_target_group"}:
            port = res.attributes.get("port")
            if isinstance(port, int) and 0 < port < 65536:
                bindings.append(
                    PortBinding(
                        component_id=res.id,
                        port=port,
                        protocol=ProtocolKind.HTTP,
                        category=PortCategory.TARGET_PORT,
                        file_path=res.file_path,
                        line=res.line_start,
                        epistemic_status=EpistemicStatus.FACT_DIRECT,
                    )
                )
        elif res.resource_type == "aws_security_group":
            for ing in res.attributes.get("ingress") or []:
                if not isinstance(ing, dict):
                    continue
                fp = ing.get("from_port")
                cidrs = ing.get("cidr_blocks") or []
                is_public = isinstance(cidrs, list) and "0.0.0.0/0" in cidrs
                if isinstance(fp, int) and 0 < fp < 65536:
                    edges.append(
                        CommunicationEdge(
                            source_service="0.0.0.0/0" if is_public else "restricted_cidr",
                            destination_service=res.id,
                            protocol=ProtocolKind.TCP,
                            port=fp,
                            direction="ingress",
                            config_source="terraform",
                            evidence_location=f"{res.file_path}:{res.line_start or 1}",
                            expected_reachability=(
                                "publicly_exposed" if is_public else "internal_only"
                            ),
                            security_restrictions=[f"cidrs={cidrs}"],
                            validation_status=EpistemicStatus.FACT_STATIC_INFERRED,
                            potential_misconfiguration=(
                                f"Port {fp} exposed to 0.0.0.0/0"
                                if is_public and fp in {22, 3389, 5432, 3306, 6379, 27017}
                                else None
                            ),
                        )
                    )
        elif res.iac_source == "kubernetes" and res.resource_type == "Service":
            spec = res.attributes.get("spec") or {}
            for sp in spec.get("ports") or []:
                if not isinstance(sp, dict):
                    continue
                port = sp.get("port")
                tp = sp.get("targetPort")
                if isinstance(port, int) and 0 < port < 65536:
                    bindings.append(
                        PortBinding(
                            component_id=res.id,
                            port=port,
                            protocol=ProtocolKind.TCP,
                            category=PortCategory.SERVICE_PORT,
                            file_path=res.file_path,
                            epistemic_status=EpistemicStatus.FACT_DIRECT,
                        )
                    )
                if isinstance(tp, int) and 0 < tp < 65536:
                    bindings.append(
                        PortBinding(
                            component_id=res.id,
                            port=tp,
                            protocol=ProtocolKind.TCP,
                            category=PortCategory.TARGET_PORT,
                            file_path=res.file_path,
                            epistemic_status=EpistemicStatus.FACT_DIRECT,
                        )
                    )

    return CommunicationMatrix(port_bindings=bindings, edges=edges)
