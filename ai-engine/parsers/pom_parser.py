"""Safe XML parser for Maven pom.xml files using defusedxml (XXE-protected)."""

from __future__ import annotations

import re
import defusedxml.ElementTree as ET

from parsers.models import ParsedPomFile, PomDependencyInfo, PomModuleInfo


def _strip_tag(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _find_child_text(element, tag_name: str) -> str | None:
    for child in element:
        if _strip_tag(child.tag) == tag_name:
            text = (child.text or "").strip()
            return text or None
    return None


def _find_line_ranges(content: str, tag_name: str) -> list[tuple[int, int]]:
    pattern = re.compile(rf"<{tag_name}\b.*?</{tag_name}>", re.DOTALL)
    ranges: list[tuple[int, int]] = []
    for match in pattern.finditer(content):
        start_line = content[: match.start()].count("\n") + 1
        end_line = content[: match.end()].count("\n") + 1
        ranges.append((start_line, end_line))
    return ranges


def parse_pom(content: str) -> ParsedPomFile:
    """Parse a Maven pom.xml without allowing external XML entity expansion."""
    root = ET.fromstring(content)

    group_id = _find_child_text(root, "groupId")
    artifact_id = _find_child_text(root, "artifactId")
    version = _find_child_text(root, "version")
    packaging = _find_child_text(root, "packaging") or "jar"
    name = _find_child_text(root, "name")

    parent_group_id = None
    parent_artifact_id = None
    parent_version = None
    for child in root:
        if _strip_tag(child.tag) == "parent":
            parent_group_id = _find_child_text(child, "groupId")
            parent_artifact_id = _find_child_text(child, "artifactId")
            parent_version = _find_child_text(child, "version")
            if group_id is None:
                group_id = parent_group_id
            if version is None:
                version = parent_version

    modules: list[PomModuleInfo] = []
    module_lines = _find_line_ranges(content, "module")
    module_idx = 0
    for child in root:
        if _strip_tag(child.tag) == "modules":
            for mod in child:
                if _strip_tag(mod.tag) == "module" and mod.text:
                    ls, le = (
                        module_lines[module_idx]
                        if module_idx < len(module_lines)
                        else (1, 1)
                    )
                    modules.append(
                        PomModuleInfo(name=mod.text.strip(), line_start=ls, line_end=le)
                    )
                    module_idx += 1

    dependencies: list[PomDependencyInfo] = []
    dep_lines = _find_line_ranges(content, "dependency")
    dep_idx = 0
    for child in root:
        if _strip_tag(child.tag) == "dependencies":
            for dep in child:
                if _strip_tag(dep.tag) == "dependency":
                    ls, le = (
                        dep_lines[dep_idx] if dep_idx < len(dep_lines) else (1, 1)
                    )
                    dep_idx += 1
                    g = _find_child_text(dep, "groupId") or ""
                    a = _find_child_text(dep, "artifactId") or ""
                    v = _find_child_text(dep, "version")
                    s = _find_child_text(dep, "scope")
                    dependencies.append(
                        PomDependencyInfo(
                            group_id=g,
                            artifact_id=a,
                            version=v,
                            scope=s,
                            line_start=ls,
                            line_end=le,
                        )
                    )

    return ParsedPomFile(
        group_id=group_id,
        artifact_id=artifact_id,
        version=version,
        packaging=packaging,
        name=name,
        parent_group_id=parent_group_id,
        parent_artifact_id=parent_artifact_id,
        parent_version=parent_version,
        modules=modules,
        dependencies=dependencies,
    )
