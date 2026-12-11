"""YAML parser preserving dotted configuration key paths and line numbers."""

from __future__ import annotations

from typing import Any
import yaml

from parsers.models import ParsedYamlFile, YamlEntryInfo


_SAFE_LOADER = yaml.SafeLoader("")


def _node_to_python(node: yaml.Node) -> Any:
    if isinstance(node, yaml.ScalarNode):
        return _SAFE_LOADER.construct_object(node, deep=True)
    if isinstance(node, yaml.SequenceNode):
        return [_node_to_python(item) for item in node.value]
    if isinstance(node, yaml.MappingNode):
        return {_node_to_python(k): _node_to_python(v) for k, v in node.value}
    return None


def _collect_entries(
    node: yaml.Node,
    prefix: str,
    entries: list[YamlEntryInfo],
) -> None:
    if isinstance(node, yaml.MappingNode):
        for key_node, val_node in node.value:
            key = str(_node_to_python(key_node))
            path = f"{prefix}.{key}" if prefix else key
            if isinstance(val_node, yaml.MappingNode):
                _collect_entries(val_node, path, entries)
            elif isinstance(val_node, yaml.SequenceNode):
                entries.append(
                    YamlEntryInfo(
                        key_path=path,
                        value=_node_to_python(val_node),
                        line_start=key_node.start_mark.line + 1,
                        line_end=val_node.end_mark.line + 1,
                    )
                )
            else:
                entries.append(
                    YamlEntryInfo(
                        key_path=path,
                        value=_node_to_python(val_node),
                        line_start=key_node.start_mark.line + 1,
                        line_end=val_node.end_mark.line + 1,
                    )
                )


def parse_yaml(content: str) -> ParsedYamlFile:
    """Parse single- or multi-document YAML safely using yaml.compose_all."""
    entries: list[YamlEntryInfo] = []
    for doc in yaml.compose_all(content, Loader=yaml.SafeLoader):
        if doc is not None:
            _collect_entries(doc, "", entries)
    return ParsedYamlFile(entries=entries)
