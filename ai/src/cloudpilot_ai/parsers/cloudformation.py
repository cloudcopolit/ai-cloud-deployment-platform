"""CloudFormation and AWS SAM YAML/JSON deterministic parser."""

from __future__ import annotations

import json
import re
from typing import Any

import yaml

from cloudpilot_ai.models.cir import IaCResource


class _CfnLoader(yaml.SafeLoader):
    """Safe YAML loader supporting CloudFormation intrinsic tags (!Ref, !GetAtt, !Sub, etc.)."""


def _cfn_tag(loader: yaml.SafeLoader, tag_suffix: str, node: yaml.Node) -> Any:
    key = "Ref" if tag_suffix == "Ref" else f"Fn::{tag_suffix}"
    if isinstance(node, yaml.ScalarNode):
        val = loader.construct_scalar(node)
        if tag_suffix == "GetAtt" and isinstance(val, str) and "." in val:
            return {key: val.split(".", 1)}
        return {key: val}
    if isinstance(node, yaml.SequenceNode):
        return {key: loader.construct_sequence(node)}
    if isinstance(node, yaml.MappingNode):
        return {key: loader.construct_mapping(node)}
    return None


_CfnLoader.add_multi_constructor("!", _cfn_tag)


def _collect_cfn_refs(obj: Any, out: set[str]) -> None:
    if isinstance(obj, dict):
        if "Ref" in obj and isinstance(obj["Ref"], str):
            out.add(obj["Ref"])
        if "Fn::GetAtt" in obj:
            val = obj["Fn::GetAtt"]
            if isinstance(val, list) and val:
                out.add(str(val[0]))
            elif isinstance(val, str) and "." in val:
                out.add(val.split(".", 1)[0])
        if "Fn::Sub" in obj:
            sub = obj["Fn::Sub"]
            tmpl = sub[0] if isinstance(sub, list) and sub else sub
            if isinstance(tmpl, str):
                for m in re.findall(r"\$\{([A-Za-z0-9]+)(?:\.[A-Za-z0-9]+)?\}", tmpl):
                    if not m.startswith("AWS::"):
                        out.add(m)
        for v in obj.values():
            _collect_cfn_refs(v, out)
    elif isinstance(obj, list):
        for item in obj:
            _collect_cfn_refs(item, out)


def is_cloudformation_template(text: str) -> bool:
    return "AWSTemplateFormatVersion" in text or (
        "Resources" in text and ("AWS::" in text or "AWS::Serverless" in text)
    )


def parse_cloudformation_file(path: str, text: str) -> list[IaCResource]:
    """Parse CloudFormation/SAM YAML or JSON templates into IaCResource entries."""
    try:
        data = (
            json.loads(text)
            if path.lower().endswith(".json")
            else yaml.load(text, Loader=_CfnLoader)  # noqa: S506 - SafeLoader subclass
        )
    except (ValueError, yaml.YAMLError):
        return []
    if not isinstance(data, dict) or not isinstance(data.get("Resources"), dict):
        return []
    resources: list[IaCResource] = []
    for logical_name, spec in data["Resources"].items():
        if not isinstance(spec, dict):
            continue
        res_type = str(spec.get("Type") or "")
        if not res_type:
            continue
        props = spec.get("Properties") if isinstance(spec.get("Properties"), dict) else {}
        refs: set[str] = set()
        _collect_cfn_refs(props, refs)
        dep_raw = spec.get("DependsOn")
        depends_on = (
            [str(dep_raw)]
            if isinstance(dep_raw, str)
            else [str(d) for d in dep_raw]
            if isinstance(dep_raw, list)
            else []
        )
        resources.append(
            IaCResource(
                id=f"cfn:{logical_name}",
                provider="aws" if res_type.startswith("AWS::") else "other",
                iac_source="cloudformation",
                resource_type=res_type,
                logical_name=str(logical_name),
                file_path=path,
                attributes=props if isinstance(props, dict) else {},
                references=sorted(refs),
                depends_on=depends_on,
            )
        )
    return resources
