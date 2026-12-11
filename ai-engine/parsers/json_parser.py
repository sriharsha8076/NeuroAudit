"""JSON and JSON Schema parser with key-level line location."""

from __future__ import annotations

import json
import re
from typing import Any

from parsers.models import JsonFieldInfo, ParsedJsonFile


def _json_type_name(val: Any) -> str:
    if isinstance(val, dict):
        return "object"
    if isinstance(val, list):
        return "array"
    if isinstance(val, bool):
        return "boolean"
    if isinstance(val, int):
        return "integer"
    if isinstance(val, float):
        return "number"
    if val is None:
        return "null"
    return "string"


def find_key_line(content: str, key: str, start_after: int = 1) -> tuple[int, int]:
    """Locate the 1-indexed line where a JSON key first appears."""
    pattern = re.compile(rf'"{re.escape(key)}"\s*:')
    lines = content.splitlines()
    for idx in range(max(0, start_after - 1), len(lines)):
        if pattern.search(lines[idx]):
            return idx + 1, idx + 1
    return 1, 1


def parse_json(content: str) -> ParsedJsonFile:
    """Parse JSON objects, arrays, and JSON Schema property definitions."""
    data = json.loads(content)
    if isinstance(data, list):
        return ParsedJsonFile(root_kind="array")
    if not isinstance(data, dict):
        return ParsedJsonFile(root_kind="scalar")

    is_schema = "$schema" in data or (
        "properties" in data and isinstance(data["properties"], dict)
    )
    root_kind = "json_schema" if is_schema else "object"

    keys: list[JsonFieldInfo] = []
    for k, v in data.items():
        ls, le = find_key_line(content, str(k))
        keys.append(
            JsonFieldInfo(
                name=str(k),
                value_type=_json_type_name(v),
                line_start=ls,
                line_end=le,
            )
        )

    schema_props: list[JsonFieldInfo] = []
    if is_schema and isinstance(data.get("properties"), dict):
        props_line, _ = find_key_line(content, "properties")
        for prop_name, prop_def in data["properties"].items():
            ls, le = find_key_line(content, str(prop_name), start_after=props_line)
            if isinstance(prop_def, dict):
                prop_type = str(prop_def.get("type", "any"))
                desc = prop_def.get("description")
                unit = prop_def.get("unit") or prop_def.get("x-unit")
            else:
                prop_type = _json_type_name(prop_def)
                desc = None
                unit = None
            schema_props.append(
                JsonFieldInfo(
                    name=str(prop_name),
                    value_type=prop_type,
                    description=str(desc) if desc is not None else None,
                    unit=str(unit) if unit is not None else None,
                    line_start=ls,
                    line_end=le,
                )
            )

    return ParsedJsonFile(
        root_kind=root_kind,  # type: ignore[arg-type]
        keys=keys,
        schema_properties=schema_props,
    )
