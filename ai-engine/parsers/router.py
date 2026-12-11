"""File-type detection and parser dispatch router."""

from __future__ import annotations

import json
from pathlib import Path
import yaml

from parsers.java_parser import parse_java
from parsers.json_parser import parse_json
from parsers.markdown_parser import parse_markdown
from parsers.models import ParsedDocument
from parsers.openapi_parser import parse_openapi
from parsers.pom_parser import parse_pom
from parsers.sql_parser import parse_sql
from parsers.yaml_parser import parse_yaml


def _is_openapi_mapping(obj: object) -> bool:
    return (
        isinstance(obj, dict)
        and ("openapi" in obj or "swagger" in obj)
        and "paths" in obj
    )


def detect_file_type(rel_path: str | Path, content: str) -> str:
    """Determine normalized file type for parser selection."""
    path = Path(rel_path)
    name = path.name.lower()
    suffix = path.suffix.lower()

    if name == "pom.xml":
        return "pom"
    if suffix == ".java":
        return "java"
    if suffix == ".sql":
        return "sql"
    if suffix in {".md", ".markdown"}:
        return "markdown"
    if suffix in {".yml", ".yaml"}:
        try:
            loaded = yaml.safe_load(content)
            if _is_openapi_mapping(loaded):
                return "openapi"
        except yaml.YAMLError:
            pass
        return "yaml"
    if suffix == ".json":
        try:
            loaded = json.loads(content)
            if _is_openapi_mapping(loaded):
                return "openapi"
        except json.JSONDecodeError:
            pass
        return "json"
    if suffix == ".properties":
        return "properties"
    if suffix == ".xml":
        return "xml"
    return "text"


def _parse_properties(content: str) -> dict[str, object]:
    entries = []
    for line_no, raw in enumerate(content.splitlines(), start=1):
        stripped = raw.strip()
        if not stripped or stripped.startswith(("#", "!")):
            continue
        if "=" in stripped:
            k, v = stripped.split("=", 1)
        elif ":" in stripped:
            k, v = stripped.split(":", 1)
        else:
            continue
        entries.append(
            {
                "key_path": k.strip(),
                "value": v.strip(),
                "line_start": line_no,
                "line_end": line_no,
            }
        )
    return {"entries": entries}


def parse_file(rel_path: str | Path, content: str) -> ParsedDocument:
    """Parse an ingested file using the appropriate format-specific parser."""
    file_type = detect_file_type(rel_path, content)
    suffix = Path(rel_path).suffix.lower()

    try:
        if file_type == "java":
            return ParsedDocument(file_type="java", data=parse_java(content).model_dump())
        if file_type == "pom":
            return ParsedDocument(file_type="pom", data=parse_pom(content).model_dump())
        if file_type == "yaml":
            return ParsedDocument(file_type="yaml", data=parse_yaml(content).model_dump())
        if file_type == "json":
            return ParsedDocument(file_type="json", data=parse_json(content).model_dump())
        if file_type == "openapi":
            is_json = suffix == ".json"
            return ParsedDocument(
                file_type="openapi",
                data=parse_openapi(content, is_json=is_json).model_dump(),
            )
        if file_type == "sql":
            return ParsedDocument(file_type="sql", data=parse_sql(content).model_dump())
        if file_type == "markdown":
            return ParsedDocument(
                file_type="markdown", data=parse_markdown(content).model_dump()
            )
        if file_type == "properties":
            return ParsedDocument(file_type="properties", data=_parse_properties(content))
        return ParsedDocument(
            file_type=file_type,
            data={"line_count": len(content.splitlines())},
        )
    except Exception as exc:
        return ParsedDocument(
            file_type=file_type,
            data={},
            parse_error=f"{type(exc).__name__}: {exc}",
        )
