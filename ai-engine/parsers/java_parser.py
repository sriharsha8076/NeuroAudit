"""Tree-sitter based Java AST parser preserving exact 1-indexed line ranges."""

from __future__ import annotations

import re
import tree_sitter
import tree_sitter_java

from parsers.models import (
    JavaAnnotationInfo,
    JavaCallInfo,
    JavaCommentInfo,
    JavaConditionInfo,
    JavaFieldInfo,
    JavaLocalVarInfo,
    JavaMethodInfo,
    JavaObjectCreationInfo,
    JavaParamInfo,
    JavaStaticBlockInfo,
    JavaTypeInfo,
    ParsedJavaFile,
)

JAVA_LANGUAGE = tree_sitter.Language(tree_sitter_java.language())

_TYPE_NODE_MAP = {
    "class_declaration": "class",
    "interface_declaration": "interface",
    "record_declaration": "record",
    "enum_declaration": "enum",
}

_COMMENT_TYPES = {"line_comment", "block_comment"}


def _node_text(source: bytes, node: tree_sitter.Node | None) -> str:
    if node is None:
        return ""
    return source[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _clean_comment(raw: str) -> str:
    lines = []
    for line in raw.splitlines():
        cleaned = re.sub(r"^\s*(/\*\*?|//|\*+/?)\s?", "", line)
        cleaned = re.sub(r"\*/\s*$", "", cleaned).strip()
        if cleaned:
            lines.append(cleaned)
    return " ".join(lines)


def _preceding_comment(
    source: bytes, siblings: list[tree_sitter.Node], idx: int
) -> str | None:
    comments: list[str] = []
    cursor = idx - 1
    while cursor >= 0 and siblings[cursor].type in _COMMENT_TYPES:
        comments.append(_clean_comment(_node_text(source, siblings[cursor])))
        cursor -= 1
    if not comments:
        return None
    comments.reverse()
    joined = " ".join(c for c in comments if c)
    return joined or None


def _parse_annotation_args(raw_args: str) -> dict[str, str]:
    inner = raw_args.strip()
    if inner.startswith("(") and inner.endswith(")"):
        inner = inner[1:-1].strip()
    if not inner:
        return {}

    # Split top-level key=value pairs without breaking nested strings/braces.
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    in_quote: str | None = None
    escaped = False
    for ch in inner:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if ch == "\\" and in_quote:
            buf.append(ch)
            escaped = True
            continue
        if ch in {'"', "'"}:
            if in_quote == ch:
                in_quote = None
            elif in_quote is None:
                in_quote = ch
            buf.append(ch)
            continue
        if in_quote is None:
            if ch in "({[":
                depth += 1
            elif ch in ")}]":
                depth = max(0, depth - 1)
            elif ch == "," and depth == 0:
                parts.append("".join(buf).strip())
                buf = []
                continue
        buf.append(ch)
    if buf:
        parts.append("".join(buf).strip())

    parsed: dict[str, str] = {}
    for part in parts:
        if not part:
            continue
        if "=" in part and not part.startswith('"'):
            k, v = part.split("=", 1)
            parsed[k.strip()] = v.strip()
        else:
            parsed["value"] = part.strip()
    return parsed


def _extract_annotations_and_modifiers(
    source: bytes, node: tree_sitter.Node
) -> tuple[list[JavaAnnotationInfo], list[str]]:
    annotations: list[JavaAnnotationInfo] = []
    modifiers: list[str] = []

    for child in node.children:
        if child.type != "modifiers":
            continue
        for mod in child.children:
            if mod.type in {"marker_annotation", "annotation"}:
                name_node = mod.child_by_field_name("name")
                args_node = mod.child_by_field_name("arguments")
                raw = _node_text(source, mod)
                ann_name = _node_text(source, name_node) or raw.lstrip("@").split("(", 1)[0]
                args = (
                    _parse_annotation_args(_node_text(source, args_node))
                    if args_node is not None
                    else {}
                )
                annotations.append(
                    JavaAnnotationInfo(
                        name=ann_name,
                        raw=raw,
                        arguments=args,
                        line_start=mod.start_point.row + 1,
                        line_end=mod.end_point.row + 1,
                    )
                )
            elif mod.is_named or mod.type in {
                "public",
                "private",
                "protected",
                "static",
                "final",
                "abstract",
                "synchronized",
            }:
                text = _node_text(source, mod).strip()
                if text:
                    modifiers.append(text)
    return annotations, modifiers


def _extract_field_type(source: bytes, field_node: tree_sitter.Node) -> str:
    type_node = field_node.child_by_field_name("type")
    if type_node is not None:
        return _node_text(source, type_node)
    for child in field_node.children:
        if child.type not in {"modifiers", "variable_declarator", ";", ","}:
            return _node_text(source, child)
    return "Object"


def _subtree_contains_type(node: tree_sitter.Node | None, target_type: str) -> bool:
    if node is None:
        return False
    if node.type == target_type:
        return True
    return any(_subtree_contains_type(c, target_type) for c in node.children)


def _extract_body_details(
    source: bytes, body_node: tree_sitter.Node | None
) -> tuple[
    list[JavaCallInfo],
    list[JavaObjectCreationInfo],
    list[JavaLocalVarInfo],
    list[JavaConditionInfo],
    list[JavaCommentInfo],
]:
    if body_node is None:
        return [], [], [], [], []
    calls: list[JavaCallInfo] = []
    creations: list[JavaObjectCreationInfo] = []
    local_vars: list[JavaLocalVarInfo] = []
    conditions: list[JavaConditionInfo] = []
    comments: list[JavaCommentInfo] = []

    def walk(node: tree_sitter.Node) -> None:
        if node.type == "method_invocation":
            obj_node = node.child_by_field_name("object")
            name_node = node.child_by_field_name("name")
            args_node = node.child_by_field_name("arguments")
            calls.append(
                JavaCallInfo(
                    target=_node_text(source, obj_node) if obj_node else None,
                    method_name=_node_text(source, name_node),
                    arguments_raw=_node_text(source, args_node),
                    line_start=node.start_point.row + 1,
                    line_end=node.end_point.row + 1,
                )
            )
        elif node.type == "object_creation_expression":
            type_node = node.child_by_field_name("type")
            args_node = node.child_by_field_name("arguments")
            creations.append(
                JavaObjectCreationInfo(
                    type_name=_node_text(source, type_node),
                    arguments_raw=_node_text(source, args_node),
                    line_start=node.start_point.row + 1,
                    line_end=node.end_point.row + 1,
                )
            )
        elif node.type == "if_statement":
            cond_node = node.child_by_field_name("condition")
            conseq_node = node.child_by_field_name("consequence")
            expr = _node_text(source, cond_node).strip()
            if expr.startswith("(") and expr.endswith(")"):
                expr = expr[1:-1].strip()
            conditions.append(
                JavaConditionInfo(
                    expression=expr,
                    throws_exception=_subtree_contains_type(conseq_node, "throw_statement"),
                    returns_early=_subtree_contains_type(conseq_node, "return_statement"),
                    line_start=node.start_point.row + 1,
                    line_end=node.end_point.row + 1,
                )
            )
        elif node.type == "local_variable_declaration":
            v_type = _extract_field_type(source, node)
            for child in node.children:
                if child.type == "variable_declarator":
                    v_name = child.child_by_field_name("name")
                    v_val = child.child_by_field_name("value")
                    local_vars.append(
                        JavaLocalVarInfo(
                            name=_node_text(source, v_name),
                            var_type=v_type,
                            initializer=_node_text(source, v_val) if v_val else None,
                            line_start=node.start_point.row + 1,
                            line_end=node.end_point.row + 1,
                        )
                    )
        elif node.type in _COMMENT_TYPES:
            cleaned = _clean_comment(_node_text(source, node))
            if cleaned:
                comments.append(
                    JavaCommentInfo(
                        text=cleaned,
                        line_start=node.start_point.row + 1,
                        line_end=node.end_point.row + 1,
                    )
                )
        for child in node.children:
            walk(child)

    walk(body_node)
    return calls, creations, local_vars, conditions, comments


def _extract_parameters(source: bytes, params_node: tree_sitter.Node | None) -> list[JavaParamInfo]:
    if params_node is None:
        return []
    params: list[JavaParamInfo] = []
    for child in params_node.children:
        if child.type not in {"formal_parameter", "spread_parameter"}:
            continue
        anns, _ = _extract_annotations_and_modifiers(source, child)
        type_node = child.child_by_field_name("type")
        name_node = child.child_by_field_name("name")
        if name_node is None:
            # Handle spread parameter or fallback identifier
            idents = [c for c in child.children if c.type == "identifier"]
            name_node = idents[-1] if idents else None
        params.append(
            JavaParamInfo(
                name=_node_text(source, name_node),
                param_type=_node_text(source, type_node) or "Object",
                annotations=anns,
            )
        )
    return params


def _extract_type_info(
    source: bytes,
    type_node: tree_sitter.Node,
    comment: str | None,
) -> JavaTypeInfo:
    kind = _TYPE_NODE_MAP[type_node.type]
    anns, _ = _extract_annotations_and_modifiers(source, type_node)
    name_node = type_node.child_by_field_name("name")
    type_name = _node_text(source, name_node)

    fields: list[JavaFieldInfo] = []
    enum_constants: list[str] = []
    constructors: list[JavaMethodInfo] = []
    methods: list[JavaMethodInfo] = []
    static_blocks: list[JavaStaticBlockInfo] = []

    if kind == "record":
        params_node = type_node.child_by_field_name("parameters")
        for param in _extract_parameters(source, params_node):
            fields.append(
                JavaFieldInfo(
                    name=param.name,
                    field_type=param.param_type,
                    modifiers=["private", "final"],
                    annotations=param.annotations,
                    line_start=params_node.start_point.row + 1 if params_node else type_node.start_point.row + 1,
                    line_end=params_node.end_point.row + 1 if params_node else type_node.start_point.row + 1,
                )
            )

    body_node = type_node.child_by_field_name("body")
    if body_node is not None:
        members = body_node.children
        for idx, member in enumerate(members):
            if member.type == "enum_constant":
                cname_node = member.child_by_field_name("name")
                cname = _node_text(source, cname_node).strip()
                if cname:
                    enum_constants.append(cname)
            elif member.type == "static_initializer":
                blk = next((c for c in member.children if c.type == "block"), member)
                sb_calls, _, _, _, _ = _extract_body_details(source, blk)
                static_blocks.append(
                    JavaStaticBlockInfo(
                        calls=sb_calls,
                        line_start=member.start_point.row + 1,
                        line_end=member.end_point.row + 1,
                    )
                )
            elif member.type == "field_declaration":
                f_anns, f_mods = _extract_annotations_and_modifiers(source, member)
                f_type = _extract_field_type(source, member)
                f_comment = _preceding_comment(source, members, idx)
                for child in member.children:
                    if child.type == "variable_declarator":
                        v_name = child.child_by_field_name("name")
                        v_val = child.child_by_field_name("value")
                        fields.append(
                            JavaFieldInfo(
                                name=_node_text(source, v_name),
                                field_type=f_type,
                                modifiers=f_mods,
                                annotations=f_anns,
                                initializer=_node_text(source, v_val) if v_val else None,
                                comment=f_comment,
                                line_start=member.start_point.row + 1,
                                line_end=member.end_point.row + 1,
                            )
                        )
            elif member.type in {"method_declaration", "constructor_declaration"}:
                is_ctor = member.type == "constructor_declaration"
                m_anns, m_mods = _extract_annotations_and_modifiers(source, member)
                m_type = member.child_by_field_name("type")
                m_name = member.child_by_field_name("name")
                m_params = member.child_by_field_name("parameters")
                m_body = member.child_by_field_name("body") or next(
                    (
                        c
                        for c in member.children
                        if c.type in {"block", "constructor_body"}
                    ),
                    None,
                )
                m_comment = _preceding_comment(source, members, idx)
                calls, creations, local_vars, conditions, inline_comments = _extract_body_details(
                    source, m_body
                )
                target_list = constructors if is_ctor else methods
                target_list.append(
                    JavaMethodInfo(
                        name=_node_text(source, m_name),
                        return_type="<init>" if is_ctor else (_node_text(source, m_type) or "void"),
                        modifiers=m_mods,
                        annotations=m_anns,
                        parameters=_extract_parameters(source, m_params),
                        calls=calls,
                        object_creations=creations,
                        local_variables=local_vars,
                        conditions=conditions,
                        inline_comments=inline_comments,
                        comment=m_comment,
                        line_start=member.start_point.row + 1,
                        line_end=member.end_point.row + 1,
                    )
                )

    return JavaTypeInfo(
        kind=kind,  # type: ignore[arg-type]
        name=type_name,
        annotations=anns,
        fields=fields,
        enum_constants=enum_constants,
        constructors=constructors,
        methods=methods,
        static_blocks=static_blocks,
        comment=comment,
        line_start=type_node.start_point.row + 1,
        line_end=type_node.end_point.row + 1,
    )


def parse_java(content: str) -> ParsedJavaFile:
    """Parse Java source code using tree-sitter-java."""
    source = content.encode("utf-8", errors="replace")
    parser = tree_sitter.Parser(JAVA_LANGUAGE)
    tree = parser.parse(source)
    root = tree.root_node

    package_name: str | None = None
    imports: list[str] = []
    types: list[JavaTypeInfo] = []

    children = root.children
    for idx, child in enumerate(children):
        if child.type == "package_declaration":
            raw_pkg = _node_text(source, child).strip()
            package_name = re.sub(r"^package\s+|;\s*$", "", raw_pkg).strip()
        elif child.type == "import_declaration":
            raw_imp = _node_text(source, child).strip()
            imports.append(re.sub(r"^import\s+(static\s+)?|;\s*$", "", raw_imp).strip())
        elif child.type in _TYPE_NODE_MAP:
            comment = _preceding_comment(source, children, idx)
            types.append(_extract_type_info(source, child, comment))

    return ParsedJavaFile(package=package_name, imports=imports, types=types)
