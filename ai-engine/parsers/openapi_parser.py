"""OpenAPI 3.x and Swagger 2.0 parser (YAML or JSON) with line ranges."""

from __future__ import annotations

import json
import re
from typing import Any
import yaml

from parsers.models import (
    JsonFieldInfo,
    OpenApiEndpointInfo,
    OpenApiSchemaInfo,
    ParsedOpenApiFile,
)

_HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}


def _extract_schema_ref(obj: Any) -> str | None:
    if not isinstance(obj, dict):
        return None
    ref = obj.get("$ref")
    if isinstance(ref, str):
        return ref.rsplit("/", 1)[-1]
    content = obj.get("content")
    if isinstance(content, dict):
        for media_obj in content.values():
            if isinstance(media_obj, dict) and isinstance(media_obj.get("schema"), dict):
                return _extract_schema_ref(media_obj["schema"])
    schema = obj.get("schema")
    if isinstance(schema, dict):
        return _extract_schema_ref(schema)
    return None


def _build_line_index(content: str, is_json: bool) -> dict[str, tuple[int, int]]:
    line_map: dict[str, tuple[int, int]] = {}
    if not is_json:
        node = yaml.compose(content, Loader=yaml.SafeLoader)
        if isinstance(node, yaml.MappingNode):
            for k_node, v_node in node.value:
                if isinstance(k_node, yaml.ScalarNode) and k_node.value == "paths" and isinstance(v_node, yaml.MappingNode):
                    for p_node, p_val in v_node.value:
                        path_str = str(p_node.value)
                        line_map[f"path:{path_str}"] = (
                            p_node.start_mark.line + 1,
                            p_val.end_mark.line + 1,
                        )
                        if isinstance(p_val, yaml.MappingNode):
                            for m_node, m_val in p_val.value:
                                method = str(m_node.value).lower()
                                if method in _HTTP_METHODS:
                                    line_map[f"op:{method}:{path_str}"] = (
                                        m_node.start_mark.line + 1,
                                        m_val.end_mark.line + 1,
                                    )
                elif isinstance(k_node, yaml.ScalarNode) and k_node.value == "components" and isinstance(v_node, yaml.MappingNode):
                    for ck_node, cv_node in v_node.value:
                        if isinstance(ck_node, yaml.ScalarNode) and ck_node.value == "schemas" and isinstance(cv_node, yaml.MappingNode):
                            for s_node, s_val in cv_node.value:
                                line_map[f"schema:{s_node.value}"] = (
                                    s_node.start_mark.line + 1,
                                    s_val.end_mark.line + 1,
                                )
                elif isinstance(k_node, yaml.ScalarNode) and k_node.value == "definitions" and isinstance(v_node, yaml.MappingNode):
                    for s_node, s_val in v_node.value:
                        line_map[f"schema:{s_node.value}"] = (
                            s_node.start_mark.line + 1,
                            s_val.end_mark.line + 1,
                        )
    return line_map


def _find_line(content: str, token: str) -> tuple[int, int]:
    pattern = re.compile(rf'["\']?{re.escape(token)}["\']?\s*:')
    for idx, line in enumerate(content.splitlines(), start=1):
        if pattern.search(line):
            return idx, idx
    return 1, 1


def parse_openapi(content: str, is_json: bool = False) -> ParsedOpenApiFile:
    """Parse an OpenAPI 3.x or Swagger 2.0 specification."""
    raw = json.loads(content) if is_json else yaml.safe_load(content)
    if not isinstance(raw, dict):
        return ParsedOpenApiFile(spec_version="unknown")

    spec_version = str(raw.get("openapi") or raw.get("swagger") or "unknown")
    info = raw.get("info") if isinstance(raw.get("info"), dict) else {}
    title = str(info["title"]) if isinstance(info.get("title"), str) else None

    line_map = _build_line_index(content, is_json=is_json)

    endpoints: list[OpenApiEndpointInfo] = []
    paths = raw.get("paths") if isinstance(raw.get("paths"), dict) else {}
    for path_str, path_item in paths.items():
        if not isinstance(path_item, dict):
            continue
        for method, op in path_item.items():
            method_lower = str(method).lower()
            if method_lower not in _HTTP_METHODS or not isinstance(op, dict):
                continue
            ls, le = line_map.get(
                f"op:{method_lower}:{path_str}",
                line_map.get(f"path:{path_str}", _find_line(content, str(path_str))),
            )
            req_schema = _extract_schema_ref(op.get("requestBody"))
            resp_schema = None
            responses = op.get("responses")
            if isinstance(responses, dict):
                for code in ("200", "201", "202"):
                    if code in responses:
                        resp_schema = _extract_schema_ref(responses[code])
                        if resp_schema:
                            break
            endpoints.append(
                OpenApiEndpointInfo(
                    method=method_lower.upper(),
                    path=str(path_str),
                    operation_id=(
                        str(op["operationId"]) if isinstance(op.get("operationId"), str) else None
                    ),
                    summary=str(op["summary"]) if isinstance(op.get("summary"), str) else None,
                    request_schema=req_schema,
                    response_schema=resp_schema,
                    line_start=ls,
                    line_end=le,
                )
            )

    schemas_dict: dict[str, Any] = {}
    components = raw.get("components")
    if isinstance(components, dict) and isinstance(components.get("schemas"), dict):
        schemas_dict = components["schemas"]
    elif isinstance(raw.get("definitions"), dict):
        schemas_dict = raw["definitions"]

    schemas: list[OpenApiSchemaInfo] = []
    for schema_name, schema_def in schemas_dict.items():
        if not isinstance(schema_def, dict):
            continue
        ls, le = line_map.get(f"schema:{schema_name}", _find_line(content, str(schema_name)))
        props: list[JsonFieldInfo] = []
        raw_props = schema_def.get("properties")
        if isinstance(raw_props, dict):
            for p_name, p_def in raw_props.items():
                p_ls, p_le = _find_line(content, str(p_name))
                if isinstance(p_def, dict):
                    p_type = str(p_def.get("type", "any"))
                    p_desc = p_def.get("description")
                    p_unit = p_def.get("unit") or p_def.get("x-unit")
                else:
                    p_type = "any"
                    p_desc = None
                    p_unit = None
                props.append(
                    JsonFieldInfo(
                        name=str(p_name),
                        value_type=p_type,
                        description=str(p_desc) if p_desc is not None else None,
                        unit=str(p_unit) if p_unit is not None else None,
                        line_start=p_ls,
                        line_end=p_le,
                    )
                )
        schemas.append(
            OpenApiSchemaInfo(
                name=str(schema_name),
                properties=props,
                line_start=ls,
                line_end=le,
            )
        )

    return ParsedOpenApiFile(
        spec_version=spec_version,
        title=title,
        endpoints=endpoints,
        schemas=schemas,
    )
