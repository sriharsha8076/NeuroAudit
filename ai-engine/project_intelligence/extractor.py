"""Project Intelligence extractor turning IngestionInventory into a ProjectModel."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
import re
from typing import Any

from ingestion.ingestor import IngestionInventory, IngestedFileEntry
from parsers.models import JavaAnnotationInfo, JavaMethodInfo, JavaTypeInfo
from project_intelligence.models import (
    BusinessRuleInfo,
    ConfigPropertyInfo,
    DatabaseTableInfo,
    EventFieldInfo,
    EventLinkInfo,
    EventSchemaInfo,
    EvidenceSpan,
    FieldComparisonInfo,
    KafkaConsumerInfo,
    KafkaProducerInfo,
    ProjectModel,
    RestEndpointInfo,
    ServiceApiCallInfo,
    ServiceInfo,
    UnitSignal,
)
from project_intelligence.semantics_extractor import (
    extract_idempotency_links,
    extract_invariant_rules_and_checks,
    extract_ordering_facts,
    extract_relationship_usages,
    extract_state_machines_and_transitions,
    extract_timezone_links,
)
from project_intelligence.units import (
    extract_unit_from_comment,
    extract_unit_from_name,
    match_field_for_unit,
    normalize_unit,
)

_SPRING_PLACEHOLDER_RE = re.compile(r"^\$\{([^}:]+)(?::([^}]*))?\}$")
_HTTP_MAPPING_ANNOTATIONS = {
    "GetMapping": "GET",
    "PostMapping": "POST",
    "PutMapping": "PUT",
    "DeleteMapping": "DELETE",
    "PatchMapping": "PATCH",
    "RequestMapping": "REQUEST",
}

_SOURCE_KIND_PRIORITY = {
    "constant": 5,
    "literal": 5,
    "schema": 4,
    "comment": 3,
    "field_name": 2,
    "config": 1,
}


def _strip_quotes(val: str) -> str:
    s = val.strip()
    if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
        return s[1:-1]
    return s


def _is_test_path(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/").lower()
    return "/src/test/" in f"/{norm}" or norm.startswith("src/test/")


def _join_http_paths(base: str, sub: str) -> str:
    b = base.strip("/")
    s = sub.strip("/")
    joined = "/".join(part for part in (b, s) if part)
    return f"/{joined}" if joined else "/"


def _extract_annotation_path(ann: JavaAnnotationInfo) -> str:
    raw_val = ann.arguments.get("value") or ann.arguments.get("path") or ""
    raw_val = raw_val.strip().lstrip("{").rstrip("}").split(",")[0].strip()
    return _strip_quotes(raw_val)


def _split_top_level_args(args_raw: str) -> list[str]:
    inner = args_raw.strip()
    if inner.startswith("(") and inner.endswith(")"):
        inner = inner[1:-1].strip()
    if not inner:
        return []

    args: list[str] = []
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
            if ch in "({[<":
                depth += 1
            elif ch in ")}]>":
                depth = max(0, depth - 1)
            elif ch == "," and depth == 0:
                args.append("".join(buf).strip())
                buf = []
                continue
        buf.append(ch)
    if buf:
        args.append("".join(buf).strip())
    return args


def _parse_generic_type_args(field_type: str) -> list[str]:
    if "<" not in field_type or ">" not in field_type:
        return []
    inner = field_type[field_type.find("<") + 1 : field_type.rfind(">")]
    return [_simple_type_name(p.strip()) for p in _split_top_level_args(f"({inner})") if p.strip()]


def _simple_type_name(type_expr: str) -> str:
    base = type_expr.split("<", 1)[0].strip()
    return base.rsplit(".", 1)[-1].strip()


def _resolve_spring_expr(
    raw_expr: str,
    config_map: dict[str, tuple[Any, EvidenceSpan]],
) -> tuple[str, list[EvidenceSpan]]:
    cleaned = _strip_quotes(raw_expr)
    m = _SPRING_PLACEHOLDER_RE.match(cleaned)
    if not m:
        return cleaned, []
    key = m.group(1).strip()
    default_val = m.group(2)
    if key in config_map:
        cfg_val, cfg_ev = config_map[key]
        return str(cfg_val), [cfg_ev]
    if default_val is not None:
        return default_val, []
    return cleaned, []


def _choose_best_unit(signals: list[UnitSignal]) -> str | None:
    if not signals:
        return None
    best = max(
        signals,
        key=lambda s: (_SOURCE_KIND_PRIORITY.get(s.source_kind, 0), 1 if s.confidence == "high" else 0),
    )
    return best.unit


def _dedupe_signals(signals: list[UnitSignal]) -> list[UnitSignal]:
    seen: set[tuple[str, str, str, str, int]] = set()
    result: list[UnitSignal] = []
    for sig in signals:
        key = (
            sig.field_name,
            sig.unit,
            sig.source_kind,
            sig.evidence.file_path,
            sig.evidence.line_start,
        )
        if key not in seen:
            seen.add(key)
            result.append(sig)
    return result


def _dedupe_evidence(spans: list[EvidenceSpan]) -> list[EvidenceSpan]:
    seen: set[tuple[str, int, int]] = set()
    out: list[EvidenceSpan] = []
    for sp in spans:
        key = (sp.file_path, sp.line_start, sp.line_end)
        if key not in seen:
            seen.add(key)
            out.append(sp)
    return out


class _ServiceContext:
    def __init__(self, info: ServiceInfo) -> None:
        self.info = info
        self.config_map: dict[str, tuple[Any, EvidenceSpan]] = {}
        self.java_types: dict[str, tuple[str, dict[str, Any], JavaTypeInfo]] = {}
        self.java_packages: set[str] = set()
        self.event_schemas: dict[str, EventSchemaInfo] = {}


def _find_owning_service(
    rel_path: str,
    services_by_root: dict[str, _ServiceContext],
) -> _ServiceContext | None:
    norm = Path(rel_path).as_posix()
    best_match: _ServiceContext | None = None
    best_len = -1
    for root_path, ctx in services_by_root.items():
        if root_path == ".":
            if best_len < 0:
                best_match = ctx
                best_len = 0
        elif norm == root_path or norm.startswith(f"{root_path}/"):
            if len(root_path) > best_len:
                best_match = ctx
                best_len = len(root_path)
    return best_match


def _extract_services(inventory: IngestionInventory) -> dict[str, _ServiceContext]:
    pom_files = [f for f in inventory.files if f.file_type == "pom" and f.parsed.parse_error is None]
    service_roots: dict[str, _ServiceContext] = {}

    for pf in pom_files:
        data = pf.parsed.data
        packaging = str(data.get("packaging") or "jar")
        modules = data.get("modules") or []
        if packaging == "pom" and modules:
            # Parent aggregator POM, not a standalone runtime microservice.
            continue
        root = Path(pf.path).parent.as_posix()
        root_key = "." if root == "" else root
        artifact = data.get("artifact_id") or Path(root_key).name
        deps = [
            f"{d['group_id']}:{d['artifact_id']}"
            for d in (data.get("dependencies") or [])
            if d.get("artifact_id")
        ]
        svc = ServiceInfo(
            name=str(artifact),
            root_path=root_key,
            group_id=data.get("group_id"),
            artifact_id=data.get("artifact_id"),
            version=data.get("version"),
            dependencies=deps,
            evidence=[
                EvidenceSpan(
                    file_path=pf.path,
                    line_start=1,
                    line_end=max(1, pf.line_count),
                    detail=f"Maven service module {artifact}",
                )
            ],
        )
        service_roots[root_key] = _ServiceContext(svc)

    # Fallback for non-Maven repositories with Spring YAML/Java files.
    if not service_roots:
        fallback = ServiceInfo(
            name=Path(inventory.source_ref or "default-service").stem or "default-service",
            root_path=".",
            evidence=[],
        )
        service_roots["."] = _ServiceContext(fallback)

    # Attach config properties (YAML / properties) to owning services.
    for f in inventory.files:
        if _is_test_path(f.path) or f.file_type not in {"yaml", "properties"}:
            continue
        if f.parsed.parse_error is not None:
            continue
        ctx = _find_owning_service(f.path, service_roots)
        if ctx is None:
            continue

        entries = f.parsed.data.get("entries") or []
        for entry in entries:
            key = str(entry.get("key_path") or "")
            val = entry.get("value")
            ev = EvidenceSpan(
                file_path=f.path,
                line_start=int(entry.get("line_start") or 1),
                line_end=int(entry.get("line_end") or 1),
                detail=f"{key}={val}",
            )
            ctx.config_map[key] = (val, ev)
            ctx.info.config_properties.append(
                ConfigPropertyInfo(key=key, value=val, evidence=ev)
            )
            if key == "spring.application.name" and isinstance(val, str) and val.strip():
                ctx.info.name = val.strip()
                ctx.info.evidence.append(ev)
            elif key == "server.port":
                try:
                    ctx.info.port = int(val)
                except (TypeError, ValueError):
                    pass

    return service_roots


def _collect_event_schema(
    type_name: str,
    role: str,
    ctx: _ServiceContext,
) -> EventSchemaInfo | None:
    if type_name not in ctx.java_types:
        return None
    file_path, java_data, jt_dict = ctx.java_types[type_name]
    jt = JavaTypeInfo.model_validate(jt_dict)
    pkg = java_data.get("package")
    qualified = f"{pkg}.{jt.name}" if pkg else jt.name

    fields: list[EventFieldInfo] = []
    for fld in jt.fields:
        if "static" in fld.modifiers:
            continue
        signals: list[UnitSignal] = []
        ev = EvidenceSpan(
            file_path=file_path,
            line_start=fld.line_start,
            line_end=fld.line_end,
            detail=f"{jt.name}.{fld.name} ({fld.field_type})",
        )
        name_unit = extract_unit_from_name(fld.name)
        if name_unit:
            signals.append(
                UnitSignal(
                    field_name=fld.name,
                    unit=name_unit,
                    source_kind="field_name",
                    confidence="medium",
                    detail=f"Field name '{fld.name}' implies unit {name_unit}",
                    evidence=ev,
                )
            )
        comment_unit = extract_unit_from_comment(fld.comment)
        if comment_unit:
            signals.append(
                UnitSignal(
                    field_name=fld.name,
                    unit=comment_unit,
                    source_kind="comment",
                    confidence="high",
                    detail=f"Field comment on '{fld.name}': {fld.comment}",
                    evidence=ev,
                )
            )
        fields.append(
            EventFieldInfo(
                name=fld.name,
                field_type=fld.field_type,
                inferred_unit=_choose_best_unit(signals),
                unit_signals=signals,
                evidence=ev,
            )
        )

    return EventSchemaInfo(
        name=jt.name,
        qualified_name=qualified,
        service=ctx.info.name,
        role=role,  # type: ignore[arg-type]
        fields=fields,
        evidence=EvidenceSpan(
            file_path=file_path,
            line_start=jt.line_start,
            line_end=jt.line_end,
            detail=f"Event schema {qualified}",
        ),
    )


def _extract_class_constants(
    file_path: str,
    jt: JavaTypeInfo,
) -> dict[str, tuple[str, EvidenceSpan]]:
    consts: dict[str, tuple[str, EvidenceSpan]] = {}
    for fld in jt.fields:
        if fld.initializer is None:
            continue
        if "static" in fld.modifiers and "final" in fld.modifiers:
            consts[fld.name] = (
                fld.initializer,
                EvidenceSpan(
                    file_path=file_path,
                    line_start=fld.line_start,
                    line_end=fld.line_end,
                    detail=f"{jt.name}.{fld.name} = {fld.initializer}",
                ),
            )
    return consts


def _resolve_value_expr(
    raw_expr: str,
    constants: dict[str, tuple[str, EvidenceSpan]],
    config_map: dict[str, tuple[Any, EvidenceSpan]],
) -> tuple[str, list[EvidenceSpan]]:
    expr = raw_expr.strip()
    if expr in constants:
        init_val, ev = constants[expr]
        return _strip_quotes(init_val), [ev]
    if "." in expr:
        tail = expr.rsplit(".", 1)[-1]
        if tail in constants:
            init_val, ev = constants[tail]
            return _strip_quotes(init_val), [ev]
    return _resolve_spring_expr(expr, config_map)


def _collect_unit_signals_for_class_and_method(
    file_path: str,
    jt: JavaTypeInfo,
    method: JavaMethodInfo,
    ctx: _ServiceContext,
    event_schema: EventSchemaInfo | None,
) -> list[UnitSignal]:
    signals: list[UnitSignal] = []
    field_names = [f.name for f in event_schema.fields] if event_schema else ["energy", "amount", "timestamp"]

    if event_schema:
        for f in event_schema.fields:
            signals.extend(f.unit_signals)

    constants = _extract_class_constants(file_path, jt)

    # 1. Inspect class constants (e.g., ENERGY_UNIT_KWH = "kWh", EXPECTED_ENERGY_UNIT = "kWh").
    for cname, (init_raw, cev) in constants.items():
        unit = normalize_unit(init_raw)
        if unit:
            target = match_field_for_unit(unit, field_names, hint_name=cname)
            if target:
                signals.append(
                    UnitSignal(
                        field_name=target,
                        unit=unit,
                        source_kind="constant",
                        confidence="high",
                        detail=f"Constant {jt.name}.{cname} = {init_raw}",
                        evidence=cev,
                    )
                )

    # 2. Inspect constructor creations `new EventType(...)` inside the method.
    if event_schema:
        non_static_fields = [f.name for f in event_schema.fields]
        for creation in method.object_creations:
            if _simple_type_name(creation.type_name) != event_schema.name:
                continue
            args = _split_top_level_args(creation.arguments_raw)
            for idx, arg_expr in enumerate(args):
                resolved_val, ref_evs = _resolve_value_expr(
                    arg_expr, constants, ctx.config_map
                )
                unit = normalize_unit(resolved_val)
                if unit:
                    # If the constructor sets a `unit` or `*Unit` field, bind to the measured domain field.
                    arg_field_name = (
                        non_static_fields[idx] if idx < len(non_static_fields) else ""
                    )
                    low_arg = arg_field_name.lower()
                    hint = "" if (low_arg == "unit" or low_arg.endswith("unit")) else arg_field_name
                    target = match_field_for_unit(unit, field_names, hint_name=hint)
                    if target:
                        ev = ref_evs[0] if ref_evs else EvidenceSpan(
                            file_path=file_path,
                            line_start=creation.line_start,
                            line_end=creation.line_end,
                            detail=f"new {event_schema.name}{creation.arguments_raw}",
                        )
                        signals.append(
                            UnitSignal(
                                field_name=target,
                                unit=unit,
                                source_kind="literal" if not ref_evs else "constant",
                                confidence="high",
                                detail=f"Instantiated {event_schema.name} using {arg_expr} ({unit})",
                                evidence=ev,
                            )
                        )

    # 3. Inspect local variable names (e.g., `BigDecimal energyKwh = event.getEnergy();`).
    for lvar in method.local_variables:
        var_unit = extract_unit_from_name(lvar.name)
        if var_unit:
            target = match_field_for_unit(var_unit, field_names, hint_name=lvar.name)
            if target:
                signals.append(
                    UnitSignal(
                        field_name=target,
                        unit=var_unit,
                        source_kind="field_name",
                        confidence="high",
                        detail=f"Local variable '{lvar.var_type} {lvar.name}' implies unit {var_unit}",
                        evidence=EvidenceSpan(
                            file_path=file_path,
                            line_start=lvar.line_start,
                            line_end=lvar.line_end,
                            detail=f"{lvar.var_type} {lvar.name} = {lvar.initializer}",
                        ),
                    )
                )

    # 4. Inspect Javadoc and inline comments on the method.
    if method.comment:
        c_unit = extract_unit_from_comment(method.comment)
        if c_unit:
            target = match_field_for_unit(c_unit, field_names, hint_name=method.comment)
            if target:
                signals.append(
                    UnitSignal(
                        field_name=target,
                        unit=c_unit,
                        source_kind="comment",
                        confidence="high",
                        detail=f"Method comment: {method.comment}",
                        evidence=EvidenceSpan(
                            file_path=file_path,
                            line_start=method.line_start,
                            line_end=method.line_end,
                            detail=method.comment,
                        ),
                    )
                )
    for ic in method.inline_comments:
        c_unit = extract_unit_from_comment(ic.text)
        if c_unit:
            target = match_field_for_unit(c_unit, field_names, hint_name=ic.text)
            if target:
                signals.append(
                    UnitSignal(
                        field_name=target,
                        unit=c_unit,
                        source_kind="comment",
                        confidence="high",
                        detail=f"Inline comment: {ic.text}",
                        evidence=EvidenceSpan(
                            file_path=file_path,
                            line_start=ic.line_start,
                            line_end=ic.line_end,
                            detail=ic.text,
                        ),
                    )
                )

    # 5. Inspect service config property keys mentioning units (e.g., tariff-per-kwh).
    for cfg_key, (cfg_val, cfg_ev) in ctx.config_map.items():
        cfg_unit = extract_unit_from_name(cfg_key)
        if cfg_unit:
            target = match_field_for_unit(cfg_unit, field_names, hint_name=cfg_key)
            if target:
                signals.append(
                    UnitSignal(
                        field_name=target,
                        unit=cfg_unit,
                        source_kind="config",
                        confidence="medium",
                        detail=f"Config property '{cfg_key}={cfg_val}' implies unit {cfg_unit}",
                        evidence=cfg_ev,
                    )
                )

    return _dedupe_signals(signals)


def _field_unit_summary(signals: list[UnitSignal]) -> dict[str, str]:
    by_field: dict[str, list[UnitSignal]] = defaultdict(list)
    for sig in signals:
        by_field[sig.field_name].append(sig)
    out: dict[str, str] = {}
    for fname, flist in by_field.items():
        chosen = _choose_best_unit(flist)
        if chosen:
            out[fname] = chosen
    return out


def _resolve_field_value_fields(
    file_path: str,
    jt: JavaTypeInfo,
    ctx: _ServiceContext,
) -> dict[str, tuple[str, EvidenceSpan]]:
    """Map @Value-annotated fields and constructor parameters on a bean to resolved values."""
    resolved: dict[str, tuple[str, EvidenceSpan]] = {}
    for fld in jt.fields:
        for ann in fld.annotations:
            if ann.name == "Value":
                raw = ann.arguments.get("value", "")
                val, evs = _resolve_spring_expr(raw, ctx.config_map)
                if val:
                    ev = evs[0] if evs else EvidenceSpan(
                        file_path=file_path,
                        line_start=fld.line_start,
                        line_end=fld.line_end,
                        detail=f"@Value({raw})",
                    )
                    resolved[fld.name] = (val, ev)

    for ctor in jt.constructors:
        for param in ctor.parameters:
            for ann in param.annotations:
                if ann.name == "Value":
                    raw = ann.arguments.get("value", "")
                    val, evs = _resolve_spring_expr(raw, ctx.config_map)
                    if val:
                        ev = evs[0] if evs else EvidenceSpan(
                            file_path=file_path,
                            line_start=ann.line_start,
                            line_end=ann.line_end,
                            detail=f"@Value({raw})",
                        )
                        resolved[param.name] = (val, ev)
    return resolved


def extract_project_model(inventory: IngestionInventory) -> ProjectModel:
    """Extract an evidence-grounded ProjectModel from an IngestionInventory."""
    services_by_root = _extract_services(inventory)

    # Index production Java types per service.
    for f in inventory.files:
        if _is_test_path(f.path) or f.file_type != "java" or f.parsed.parse_error is not None:
            continue
        ctx = _find_owning_service(f.path, services_by_root)
        if ctx is None:
            continue
        pkg = f.parsed.data.get("package")
        if pkg:
            ctx.java_packages.add(pkg)
        for jt in f.parsed.data.get("types") or []:
            ctx.java_types[jt["name"]] = (f.path, f.parsed.data, jt)

    for ctx in services_by_root.values():
        ctx.info.packages = sorted(ctx.java_packages)

    endpoints: list[RestEndpointInfo] = []
    kafka_producers: list[KafkaProducerInfo] = []
    kafka_consumers: list[KafkaConsumerInfo] = []
    events: list[EventSchemaInfo] = []
    seen_events: set[tuple[str, str, str]] = set()
    database_tables: list[DatabaseTableInfo] = []
    api_calls: list[ServiceApiCallInfo] = []
    business_rules: list[BusinessRuleInfo] = []

    def _register_event(schema: EventSchemaInfo | None) -> None:
        if schema is None:
            return
        key = (schema.service, schema.name, schema.role)
        if key not in seen_events:
            seen_events.add(key)
            events.append(schema)

    # Analyze each service's Java types.
    for ctx in services_by_root.values():
        for type_name, (file_path, _java_data, jt_dict) in ctx.java_types.items():
            jt = JavaTypeInfo.model_validate(jt_dict)
            class_ann_names = {a.name for a in jt.annotations}
            constants = _extract_class_constants(file_path, jt)
            value_fields = _resolve_field_value_fields(file_path, jt, ctx)

            # A. JPA Entity / Table detection
            if "Entity" in class_ann_names or "Table" in class_ann_names:
                table_name = jt.name.lower()
                for a in jt.annotations:
                    if a.name == "Table" and "name" in a.arguments:
                        table_name = _strip_quotes(a.arguments["name"])
                cols = [f.name for f in jt.fields if "static" not in f.modifiers]
                database_tables.append(
                    DatabaseTableInfo(
                        service=ctx.info.name,
                        table_name=table_name,
                        columns=cols,
                        source="jpa",
                        evidence=EvidenceSpan(
                            file_path=file_path,
                            line_start=jt.line_start,
                            line_end=jt.line_end,
                            detail=f"JPA entity {jt.name}",
                        ),
                    )
                )

            # B. REST Controller endpoints
            if "RestController" in class_ann_names or "Controller" in class_ann_names:
                base_path = ""
                for a in jt.annotations:
                    if a.name == "RequestMapping":
                        base_path = _extract_annotation_path(a)
                for method in jt.methods:
                    for a in method.annotations:
                        if a.name in _HTTP_MAPPING_ANNOTATIONS:
                            http_method = _HTTP_MAPPING_ANNOTATIONS[a.name]
                            if a.name == "RequestMapping" and "method" in a.arguments:
                                http_method = a.arguments["method"].split(".")[-1].strip()
                            full_path = _join_http_paths(base_path, _extract_annotation_path(a))
                            req_type = next(
                                (
                                    p.param_type
                                    for p in method.parameters
                                    if any(pa.name == "RequestBody" for pa in p.annotations)
                                ),
                                None,
                            )
                            endpoints.append(
                                RestEndpointInfo(
                                    service=ctx.info.name,
                                    method=http_method,
                                    path=full_path,
                                    handler_class=jt.name,
                                    handler_method=method.name,
                                    request_type=req_type,
                                    response_type=method.return_type,
                                    source="java",
                                    evidence=EvidenceSpan(
                                        file_path=file_path,
                                        line_start=method.line_start,
                                        line_end=method.line_end,
                                        detail=f"{http_method} {full_path}",
                                    ),
                                )
                            )

            # C. Kafka Producers (KafkaTemplate fields + .send(...) calls)
            kafka_template_fields: dict[str, str | None] = {}
            for fld in jt.fields:
                if "KafkaTemplate" in fld.field_type:
                    type_args = _parse_generic_type_args(fld.field_type)
                    event_t = type_args[1] if len(type_args) >= 2 else None
                    kafka_template_fields[fld.name] = event_t

            # Map injected field names -> Java class names in this service for collaborator inspection.
            collaborator_fields: dict[str, str] = {}
            for fld in jt.fields:
                simple_ft = _simple_type_name(fld.field_type)
                if simple_ft in ctx.java_types:
                    collaborator_fields[fld.name] = simple_ft

            for method in jt.methods:
                for call in method.calls:
                    if call.target in kafka_template_fields and call.method_name == "send":
                        send_args = _split_top_level_args(call.arguments_raw)
                        topic_raw = send_args[0] if send_args else ""
                        if topic_raw in value_fields:
                            resolved_topic, ref_ev = value_fields[topic_raw]
                            ref_evs = [ref_ev]
                        else:
                            resolved_topic, ref_evs = _resolve_value_expr(
                                topic_raw, constants, ctx.config_map
                            )
                        event_type = kafka_template_fields[call.target]
                        ev_schema = (
                            _collect_event_schema(event_type, "producer", ctx)
                            if event_type
                            else None
                        )
                        _register_event(ev_schema)

                        signals = _collect_unit_signals_for_class_and_method(
                            file_path, jt, method, ctx, ev_schema
                        )
                        # Ensure event schema fields inherit producer method signals when applicable.
                        if ev_schema:
                            for ef in ev_schema.fields:
                                matched = [s for s in signals if s.field_name == ef.name]
                                ef.unit_signals = _dedupe_signals(ef.unit_signals + matched)
                                ef.inferred_unit = _choose_best_unit(ef.unit_signals)

                        producer_evs = _dedupe_evidence(
                            [
                                EvidenceSpan(
                                    file_path=file_path,
                                    line_start=call.line_start,
                                    line_end=call.line_end,
                                    detail=f"{call.target}.send{call.arguments_raw}",
                                )
                            ]
                            + ref_evs
                            + [s.evidence for s in signals]
                        )
                        kafka_producers.append(
                            KafkaProducerInfo(
                                service=ctx.info.name,
                                class_name=jt.name,
                                method_name=method.name,
                                topic=resolved_topic or _strip_quotes(topic_raw),
                                topic_raw=_strip_quotes(topic_raw),
                                event_type=event_type,
                                field_units=_field_unit_summary(signals),
                                unit_signals=signals,
                                evidence=producer_evs,
                            )
                        )

                    # HTTP client detection (RestTemplate / WebClient)
                    if call.target and ("restTemplate" in call.target.lower() or "webClient" in call.target.lower()):
                        api_calls.append(
                            ServiceApiCallInfo(
                                source_service=ctx.info.name,
                                client_kind=call.target,
                                target_expression=f"{call.target}.{call.method_name}{call.arguments_raw}",
                                evidence=EvidenceSpan(
                                    file_path=file_path,
                                    line_start=call.line_start,
                                    line_end=call.line_end,
                                ),
                            )
                        )

                # D. Kafka Consumers (@KafkaListener)
                kafka_ann = next(
                    (a for a in method.annotations if a.name == "KafkaListener"),
                    None,
                )
                if kafka_ann is not None:
                    topic_expr = (
                        kafka_ann.arguments.get("topics")
                        or kafka_ann.arguments.get("value")
                        or ""
                    )
                    resolved_topic, ref_evs = _resolve_value_expr(
                        topic_expr, constants, ctx.config_map
                    )
                    group_expr = kafka_ann.arguments.get("groupId")
                    resolved_group, _ = (
                        _resolve_value_expr(group_expr, constants, ctx.config_map)
                        if group_expr
                        else (None, [])
                    )
                    event_type = (
                        _simple_type_name(method.parameters[0].param_type)
                        if method.parameters
                        else None
                    )
                    ev_schema = (
                        _collect_event_schema(event_type, "consumer", ctx)
                        if event_type
                        else None
                    )
                    _register_event(ev_schema)

                    signals = _collect_unit_signals_for_class_and_method(
                        file_path, jt, method, ctx, ev_schema
                    )

                    # Follow calls from listener to collaborator service beans (e.g., BillingService).
                    for call in method.calls:
                        if call.target in collaborator_fields:
                            collab_cls_name = collaborator_fields[call.target]
                            c_file, _, c_jt_dict = ctx.java_types[collab_cls_name]
                            c_jt = JavaTypeInfo.model_validate(c_jt_dict)
                            for c_method in c_jt.methods:
                                if c_method.name == call.method_name or any(
                                    sub.method_name == c_method.name
                                    for m_iter in c_jt.methods
                                    if m_iter.name == call.method_name
                                    for sub in m_iter.calls
                                ):
                                    signals.extend(
                                        _collect_unit_signals_for_class_and_method(
                                            c_file, c_jt, c_method, ctx, ev_schema
                                        )
                                    )
                            # Also inspect DTOs/records returned or used by the collaborator (e.g., BillingRecord.energyKwh).
                            for c_method in c_jt.methods:
                                ret_simple = _simple_type_name(c_method.return_type)
                                if ret_simple in ctx.java_types:
                                    r_file, _, r_jt_dict = ctx.java_types[ret_simple]
                                    r_jt = JavaTypeInfo.model_validate(r_jt_dict)
                                    field_names = [f.name for f in ev_schema.fields] if ev_schema else ["energy"]
                                    for rf in r_jt.fields:
                                        rf_unit = extract_unit_from_name(rf.name)
                                        if rf_unit:
                                            target = match_field_for_unit(
                                                rf_unit, field_names, hint_name=rf.name
                                            )
                                            if target:
                                                signals.append(
                                                    UnitSignal(
                                                        field_name=target,
                                                        unit=rf_unit,
                                                        source_kind="field_name",
                                                        confidence="medium",
                                                        detail=f"Collaborator model {r_jt.name}.{rf.name} implies unit {rf_unit}",
                                                        evidence=EvidenceSpan(
                                                            file_path=r_file,
                                                            line_start=rf.line_start,
                                                            line_end=rf.line_end,
                                                            detail=f"{r_jt.name}.{rf.name}",
                                                        ),
                                                    )
                                                )

                    signals = _dedupe_signals(signals)
                    if ev_schema:
                        for ef in ev_schema.fields:
                            matched = [s for s in signals if s.field_name == ef.name]
                            ef.unit_signals = _dedupe_signals(ef.unit_signals + matched)
                            ef.inferred_unit = _choose_best_unit(ef.unit_signals)

                    consumer_evs = _dedupe_evidence(
                        [
                            EvidenceSpan(
                                file_path=file_path,
                                line_start=kafka_ann.line_start,
                                line_end=method.line_end,
                                detail=f"@KafkaListener {jt.name}.{method.name}",
                            )
                        ]
                        + ref_evs
                        + [s.evidence for s in signals]
                    )
                    kafka_consumers.append(
                        KafkaConsumerInfo(
                            service=ctx.info.name,
                            class_name=jt.name,
                            method_name=method.name,
                            topic=resolved_topic or _strip_quotes(topic_expr),
                            topic_raw=_strip_quotes(topic_expr),
                            group_id=resolved_group,
                            event_type=event_type,
                            field_units=_field_unit_summary(signals),
                            unit_signals=signals,
                            evidence=consumer_evs,
                        )
                    )

    # E. OpenAPI endpoints, SQL tables, JSON Schemas, and Markdown rules
    for f in inventory.files:
        if _is_test_path(f.path) or f.parsed.parse_error is not None:
            continue
        ctx = _find_owning_service(f.path, services_by_root)
        svc_name = ctx.info.name if ctx else "project"

        if f.file_type == "openapi":
            for ep in f.parsed.data.get("endpoints") or []:
                endpoints.append(
                    RestEndpointInfo(
                        service=svc_name,
                        method=ep["method"],
                        path=ep["path"],
                        request_type=ep.get("request_schema"),
                        response_type=ep.get("response_schema"),
                        source="openapi",
                        evidence=EvidenceSpan(
                            file_path=f.path,
                            line_start=ep["line_start"],
                            line_end=ep["line_end"],
                            detail=f"OpenAPI {ep['method']} {ep['path']}",
                        ),
                    )
                )
        elif f.file_type == "sql":
            for tbl in f.parsed.data.get("tables") or []:
                database_tables.append(
                    DatabaseTableInfo(
                        service=svc_name,
                        table_name=tbl["table_name"],
                        columns=[c["name"] for c in (tbl.get("columns") or [])],
                        source="sql",
                        evidence=EvidenceSpan(
                            file_path=f.path,
                            line_start=tbl["line_start"],
                            line_end=tbl["line_end"],
                            detail=f"CREATE TABLE {tbl['table_name']}",
                        ),
                    )
                )
        elif f.file_type == "json" and f.parsed.data.get("root_kind") == "json_schema":
            schema_fields: list[EventFieldInfo] = []
            for prop in f.parsed.data.get("schema_properties") or []:
                ev = EvidenceSpan(
                    file_path=f.path,
                    line_start=prop["line_start"],
                    line_end=prop["line_end"],
                    detail=f"JSON Schema property {prop['name']}",
                )
                sigs: list[UnitSignal] = []
                explicit_unit = normalize_unit(prop.get("unit"))
                if explicit_unit:
                    sigs.append(
                        UnitSignal(
                            field_name=prop["name"],
                            unit=explicit_unit,
                            source_kind="schema",
                            confidence="high",
                            detail=f"JSON Schema unit={explicit_unit}",
                            evidence=ev,
                        )
                    )
                desc_unit = extract_unit_from_comment(prop.get("description"))
                if desc_unit:
                    sigs.append(
                        UnitSignal(
                            field_name=prop["name"],
                            unit=desc_unit,
                            source_kind="comment",
                            confidence="medium",
                            detail=f"JSON Schema description: {prop.get('description')}",
                            evidence=ev,
                        )
                    )
                schema_fields.append(
                    EventFieldInfo(
                        name=prop["name"],
                        field_type=prop["value_type"],
                        inferred_unit=_choose_best_unit(sigs),
                        unit_signals=_dedupe_signals(sigs),
                        evidence=ev,
                    )
                )
            events.append(
                EventSchemaInfo(
                    name=Path(f.path).stem,
                    service=svc_name,
                    role="contract",
                    fields=schema_fields,
                    evidence=EvidenceSpan(
                        file_path=f.path,
                        line_start=1,
                        line_end=max(1, f.line_count),
                    ),
                )
            )
        elif f.file_type == "markdown":
            for b in f.parsed.data.get("bullets") or []:
                business_rules.append(
                    BusinessRuleInfo(
                        source_file=f.path,
                        service=ctx.info.name if ctx and ctx.info.root_path != "." else None,
                        rule_text=b["text"],
                        evidence=EvidenceSpan(
                            file_path=f.path,
                            line_start=b["line_start"],
                            line_end=b["line_end"],
                        ),
                    )
                )

    # F. Build Producer -> Consumer EventLinks matched by topic.
    event_by_svc_name = {(e.service, e.name, e.role): e for e in events}
    event_links: list[EventLinkInfo] = []
    for prod in kafka_producers:
        for cons in kafka_consumers:
            if prod.topic != cons.topic:
                continue
            p_schema = event_by_svc_name.get((prod.service, prod.event_type or "", "producer"))
            c_schema = event_by_svc_name.get((cons.service, cons.event_type or "", "consumer"))

            p_fields = {f.name: f for f in p_schema.fields} if p_schema else {}
            c_fields = {f.name: f for f in c_schema.fields} if c_schema else {}
            all_field_names = list(dict.fromkeys(list(p_fields.keys()) + list(c_fields.keys())))

            comparisons: list[FieldComparisonInfo] = []
            for fname in all_field_names:
                p_sigs = [s for s in prod.unit_signals if s.field_name == fname]
                c_sigs = [s for s in cons.unit_signals if s.field_name == fname]
                comparisons.append(
                    FieldComparisonInfo(
                        field_name=fname,
                        producer_type=p_fields[fname].field_type if fname in p_fields else None,
                        consumer_type=c_fields[fname].field_type if fname in c_fields else None,
                        producer_unit=prod.field_units.get(fname)
                        or (p_fields[fname].inferred_unit if fname in p_fields else None),
                        consumer_unit=cons.field_units.get(fname)
                        or (c_fields[fname].inferred_unit if fname in c_fields else None),
                        producer_signals=p_sigs,
                        consumer_signals=c_sigs,
                    )
                )

            event_links.append(
                EventLinkInfo(
                    topic=prod.topic,
                    producer_service=prod.service,
                    consumer_service=cons.service,
                    producer_event=prod.event_type,
                    consumer_event=cons.event_type,
                    shared_fields=comparisons,
                    evidence=_dedupe_evidence(prod.evidence[:2] + cons.evidence[:2]),
                )
            )

    timezone_links = extract_timezone_links(
        event_links, kafka_producers, kafka_consumers, events, services_by_root
    )
    state_machines, observed_transitions = extract_state_machines_and_transitions(
        services_by_root, kafka_producers, kafka_consumers, business_rules, events
    )
    ordering_rules, observed_emissions, consumer_ordering_checks = extract_ordering_facts(
        services_by_root, kafka_producers, kafka_consumers, business_rules, events
    )
    idempotency_links = extract_idempotency_links(
        event_links, kafka_producers, kafka_consumers, events, services_by_root
    )
    relationship_usages = extract_relationship_usages(services_by_root)
    invariant_rules, invariant_checks = extract_invariant_rules_and_checks(
        inventory, services_by_root, business_rules, kafka_consumers
    )

    return ProjectModel(
        project_id=inventory.project_id,
        source_type=inventory.source_type,
        source_ref=inventory.source_ref,
        services=[ctx.info for ctx in services_by_root.values()],
        endpoints=endpoints,
        events=events,
        kafka_producers=kafka_producers,
        kafka_consumers=kafka_consumers,
        event_links=event_links,
        database_tables=database_tables,
        api_calls=api_calls,
        business_rules=business_rules,
        timezone_links=timezone_links,
        state_machines=state_machines,
        observed_transitions=observed_transitions,
        event_ordering_rules=ordering_rules,
        observed_event_emissions=observed_emissions,
        consumer_ordering_checks=consumer_ordering_checks,
        idempotency_links=idempotency_links,
        relationship_usages=relationship_usages,
        invariant_rules=invariant_rules,
        invariant_checks=invariant_checks,
    )
