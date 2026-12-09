"""Kubernetes multi-document YAML & Helm chart deterministic parser."""

from __future__ import annotations

from typing import Any

import yaml

from cloudpilot_ai.models.cir import IaCResource


def parse_kubernetes_manifests(path: str, text: str) -> list[IaCResource]:
    """Parse multi-document Kubernetes YAML files into normalized IaCResource objects."""
    resources: list[IaCResource] = []
    try:
        docs = list(yaml.safe_load_all(text))
    except yaml.YAMLError:
        return []
    for idx, doc in enumerate(docs):
        if not isinstance(doc, dict):
            continue
        kind = doc.get("kind")
        api_version = doc.get("apiVersion")
        meta_raw = doc.get("metadata")
        meta: dict[str, Any] = meta_raw if isinstance(meta_raw, dict) else {}
        if not kind or not api_version:
            continue
        name = str(meta.get("name") or f"unnamed-{idx}")
        ns = str(meta.get("namespace") or "default")
        spec = doc.get("spec") if isinstance(doc.get("spec"), dict) else {}
        attrs: dict[str, Any] = {
            "apiVersion": str(api_version),
            "namespace": ns,
            "labels": meta.get("labels") or {},
            "spec": spec,
        }
        if "data" in doc and isinstance(doc["data"], dict):
            # Never keep secret values from K8s Secret objects: keys only.
            attrs["data_keys"] = sorted(str(k) for k in doc["data"])
        if "stringData" in doc and isinstance(doc["stringData"], dict):
            attrs["data_keys"] = sorted(
                set(attrs.get("data_keys", [])) | {str(k) for k in doc["stringData"]}
            )
        resources.append(
            IaCResource(
                id=f"k8s:{kind}/{ns}/{name}",
                provider="kubernetes",
                iac_source="kubernetes",
                resource_type=str(kind),
                logical_name=name,
                file_path=path,
                attributes=attrs,
            )
        )
    return resources


def parse_helm_chart(path: str, text: str) -> list[IaCResource]:
    """Parse Helm Chart.yaml or values.yaml into normalized IaCResource metadata."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return []
    if not isinstance(data, dict):
        return []
    name = path.rsplit("/", 1)[-1].lower()
    if name == "chart.yaml" and "name" in data:
        return [
            IaCResource(
                id=f"helm:Chart/{data['name']}",
                provider="kubernetes",
                iac_source="helm",
                resource_type="HelmChart",
                logical_name=str(data["name"]),
                file_path=path,
                attributes={
                    "version": data.get("version"),
                    "appVersion": data.get("appVersion"),
                    "dependencies": data.get("dependencies") or [],
                },
            )
        ]
    if name in {"values.yaml", "values.yml"}:
        return [
            IaCResource(
                id=f"helm:Values/{path}",
                provider="kubernetes",
                iac_source="helm",
                resource_type="HelmValues",
                logical_name=path,
                file_path=path,
                attributes=data,
            )
        ]
    return []
