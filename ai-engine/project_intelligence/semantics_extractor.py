"""Extended semantic extractors for S13a..S13g (timezone, state, ordering, idempotency, relationships, invariants)."""

from __future__ import annotations

import re
from typing import Any

from ingestion.ingestor import IngestionInventory
from parsers.models import JavaMethodInfo, JavaTypeInfo
from project_intelligence.models import (
    BusinessInvariantRuleInfo,
    BusinessRuleInfo,
    ConsumerOrderingCheckInfo,
    EventLinkInfo,
    EventOrderingRuleInfo,
    EventSchemaInfo,
    EvidenceSpan,
    IdempotencyLinkInfo,
    KafkaConsumerInfo,
    KafkaProducerInfo,
    ObservedEventEmissionInfo,
    ObservedInvariantCheckInfo,
    ObservedTransitionInfo,
    RelationshipUsageInfo,
    StateMachineInfo,
    TimezoneLinkInfo,
    TimezoneSignal,
)
from project_intelligence.units import normalize_timezone, split_identifier_tokens

_TIMESTAMP_FIELD_NAMES = {
    "timestamp",
    "capturedat",
    "requestedat",
    "settledat",
    "billedat",
    "createdat",
    "updatedat",
    "occurredat",
}

_IDEMPOTENCY_FIELD_NAMES = {
    "idempotencykey",
    "eventid",
    "requestid",
    "dedupkey",
    "messageid",
}

_ENUM_CONST_QUALIFIED_RE = re.compile(r"\b([A-Z][A-Za-z0-9_]*)\.([A-Z][A-Z0-9_]+)\b")
_PLAIN_STATE_STRING_RE = re.compile(r'^"([A-Z][A-Z0-9_]+)"$')
_SQL_CHECK_REFUND_RE = re.compile(
    r"CHECK\s*\(\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*(<=|<)\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\)",
    re.IGNORECASE,
)


def _simple_name(type_expr: str) -> str:
    return type_expr.split("<", 1)[0].strip().rsplit(".", 1)[-1]


def _split_args(raw: str) -> list[str]:
    inner = raw.strip()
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


def _find_timestamp_field(schema: EventSchemaInfo | None) -> str:
    if schema:
        for fld in schema.fields:
            if fld.name.lower() in _TIMESTAMP_FIELD_NAMES or "time" in fld.name.lower() or fld.name.lower().endswith("at"):
                return fld.name
    return "timestamp"


def _collect_timezone_signals_for_type(
    file_path: str,
    jt: JavaTypeInfo,
    method: JavaMethodInfo | None,
    config_map: dict[str, tuple[Any, EvidenceSpan]],
    target_field: str,
    event_name: str | None,
) -> list[TimezoneSignal]:
    sigs: list[TimezoneSignal] = []

    for fld in jt.fields:
        if fld.initializer and "static" in fld.modifiers:
            tz = normalize_timezone(fld.initializer)
            if tz and any(k in fld.name.upper() for k in ("ZONE", "TZ", "TIMEZONE")):
                sigs.append(
                    TimezoneSignal(
                        field_name=target_field,
                        timezone=tz,
                        source_kind="constant",
                        detail=f"Constant {jt.name}.{fld.name} = {fld.initializer}",
                        evidence=EvidenceSpan(
                            file_path=file_path,
                            line_start=fld.line_start,
                            line_end=fld.line_end,
                            detail=f"{jt.name}.{fld.name}",
                        ),
                    )
                )

    methods_to_scan = [method] if method is not None else jt.methods
    for m in methods_to_scan:
        for call in m.calls:
            if call.method_name in {"of", "system", "now", "atZone", "atOffset", "parse"} or (
                call.target and ("Zone" in call.target or "Clock" in call.target)
            ):
                blob = f"{call.target or ''}.{call.method_name}{call.arguments_raw}"
                tz = normalize_timezone(blob)
                if tz:
                    sigs.append(
                        TimezoneSignal(
                            field_name=target_field,
                            timezone=tz,
                            source_kind="zone_call",
                            detail=f"Timezone call {blob}",
                            evidence=EvidenceSpan(
                                file_path=file_path,
                                line_start=call.line_start,
                                line_end=call.line_end,
                                detail=blob,
                            ),
                        )
                    )
        for creation in m.object_creations:
            if event_name and _simple_name(creation.type_name) == event_name:
                for arg in _split_args(creation.arguments_raw):
                    tz = normalize_timezone(arg)
                    if tz:
                        sigs.append(
                            TimezoneSignal(
                                field_name=target_field,
                                timezone=tz,
                                source_kind="event_literal",
                                detail=f"Event timestamp timezone literal {arg} -> {tz}",
                                evidence=EvidenceSpan(
                                    file_path=file_path,
                                    line_start=creation.line_start,
                                    line_end=creation.line_end,
                                    detail=f"new {event_name}{creation.arguments_raw}",
                                ),
                            )
                        )
        for ic in m.inline_comments:
            tz = normalize_timezone(ic.text)
            if tz and ("timezone" in ic.text.lower() or "utc" in ic.text.lower() or "ist" in ic.text.lower() or "kolkata" in ic.text.lower()):
                sigs.append(
                    TimezoneSignal(
                        field_name=target_field,
                        timezone=tz,
                        source_kind="comment",
                        detail=f"Comment implies timezone {tz}: {ic.text}",
                        evidence=EvidenceSpan(
                            file_path=file_path,
                            line_start=ic.line_start,
                            line_end=ic.line_end,
                            detail=ic.text,
                        ),
                    )
                )

    for key, (val, ev) in config_map.items():
        if "time-zone" in key or "timezone" in key:
            tz = normalize_timezone(str(val))
            if tz:
                sigs.append(
                    TimezoneSignal(
                        field_name=target_field,
                        timezone=tz,
                        source_kind="config",
                        detail=f"Config {key}={val}",
                        evidence=ev,
                    )
                )

    # Deduplicate by (timezone, file, line)
    seen: set[tuple[str, str, int]] = set()
    deduped: list[TimezoneSignal] = []
    for s in sigs:
        k = (s.timezone, s.evidence.file_path, s.evidence.line_start)
        if k not in seen:
            seen.add(k)
            deduped.append(s)
    return deduped


def _pick_timezone(signals: list[TimezoneSignal]) -> str | None:
    if not signals:
        return None
    priority = {"event_literal": 5, "zone_call": 4, "constant": 3, "comment": 2, "config": 1}
    best = max(signals, key=lambda s: priority.get(s.source_kind, 0))
    return best.timezone


def extract_timezone_links(
    event_links: list[EventLinkInfo],
    kafka_producers: list[KafkaProducerInfo],
    kafka_consumers: list[KafkaConsumerInfo],
    events: list[EventSchemaInfo],
    service_contexts: dict[str, Any],
) -> list[TimezoneLinkInfo]:
    """Compare producer and consumer timezone signals across Kafka EventLinks."""
    ctx_by_name = {ctx.info.name: ctx for ctx in service_contexts.values()}
    schema_map = {(e.service, e.name, e.role): e for e in events}
    prod_map = {(p.service, p.topic): p for p in kafka_producers}
    cons_map = {(c.service, c.topic): c for c in kafka_consumers}

    links: list[TimezoneLinkInfo] = []
    for link in event_links:
        prod = prod_map.get((link.producer_service, link.topic))
        cons = cons_map.get((link.consumer_service, link.topic))
        if not prod or not cons:
            continue
        p_ctx = ctx_by_name.get(link.producer_service)
        c_ctx = ctx_by_name.get(link.consumer_service)
        if not p_ctx or not c_ctx:
            continue

        p_schema = schema_map.get((link.producer_service, link.producer_event or "", "producer"))
        c_schema = schema_map.get((link.consumer_service, link.consumer_event or "", "consumer"))
        field_name = _find_timestamp_field(p_schema or c_schema)

        p_sigs: list[TimezoneSignal] = []
        if prod.class_name in p_ctx.java_types:
            p_file, _, p_jt_dict = p_ctx.java_types[prod.class_name]
            p_jt = JavaTypeInfo.model_validate(p_jt_dict)
            p_method = next((m for m in p_jt.methods if m.name == prod.method_name), None)
            p_sigs.extend(
                _collect_timezone_signals_for_type(
                    p_file, p_jt, p_method, p_ctx.config_map, field_name, link.producer_event
                )
            )

        c_sigs: list[TimezoneSignal] = []
        if cons.class_name in c_ctx.java_types:
            c_file, _, c_jt_dict = c_ctx.java_types[cons.class_name]
            c_jt = JavaTypeInfo.model_validate(c_jt_dict)
            c_method = next((m for m in c_jt.methods if m.name == cons.method_name), None)
            c_sigs.extend(
                _collect_timezone_signals_for_type(
                    c_file, c_jt, c_method, c_ctx.config_map, field_name, link.consumer_event
                )
            )
            # Also follow collaborators invoked by @KafkaListener (e.g., SettlementService).
            collab_fields = {
                f.name: _simple_name(f.field_type)
                for f in c_jt.fields
                if _simple_name(f.field_type) in c_ctx.java_types
            }
            if c_method:
                for call in c_method.calls:
                    if call.target in collab_fields:
                        cname = collab_fields[call.target]
                        cf, _, cjt_d = c_ctx.java_types[cname]
                        cjt = JavaTypeInfo.model_validate(cjt_d)
                        cm = next((m for m in cjt.methods if m.name == call.method_name), None)
                        c_sigs.extend(
                            _collect_timezone_signals_for_type(
                                cf, cjt, cm, c_ctx.config_map, field_name, link.consumer_event
                            )
                        )

        p_tz = _pick_timezone(p_sigs)
        c_tz = _pick_timezone(c_sigs)
        if p_tz or c_tz:
            links.append(
                TimezoneLinkInfo(
                    topic=link.topic,
                    producer_service=link.producer_service,
                    consumer_service=link.consumer_service,
                    event_name=link.producer_event or link.consumer_event or link.topic,
                    field_name=field_name,
                    producer_timezone=p_tz,
                    consumer_timezone=c_tz,
                    producer_signals=p_sigs,
                    consumer_signals=c_sigs,
                )
            )
    return links


def extract_state_machines_and_transitions(
    service_contexts: dict[str, Any],
    kafka_producers: list[KafkaProducerInfo],
    kafka_consumers: list[KafkaConsumerInfo],
    business_rules: list[BusinessRuleInfo],
    events: list[EventSchemaInfo],
) -> tuple[list[StateMachineInfo], list[ObservedTransitionInfo]]:
    """Extract state machine enums, transition maps, and observed state transitions."""
    machines: list[StateMachineInfo] = []
    observed: list[ObservedTransitionInfo] = []
    all_states: set[str] = set()

    for ctx in service_contexts.values():
        svc = ctx.info.name
        enums: dict[str, list[str]] = {}
        for type_name, (file_path, _, jt_dict) in ctx.java_types.items():
            jt = JavaTypeInfo.model_validate(jt_dict)
            if jt.kind == "enum" and jt.enum_constants:
                enums[type_name] = list(jt.enum_constants)
                all_states.update(jt.enum_constants)

        # Look for static transition map definitions (`rules.put(Status.FROM, EnumSet.of(Status.TO1, ...))`).
        for type_name, (file_path, _, jt_dict) in ctx.java_types.items():
            jt = JavaTypeInfo.model_validate(jt_dict)
            for sb in jt.static_blocks:
                transitions: dict[str, list[str]] = {}
                for call in sb.calls:
                    if call.method_name == "put":
                        args = _split_args(call.arguments_raw)
                        if len(args) == 2:
                            m_from = _ENUM_CONST_QUALIFIED_RE.search(args[0])
                            to_states = [m.group(2) for m in _ENUM_CONST_QUALIFIED_RE.finditer(args[1])]
                            if m_from:
                                src_state = m_from.group(2)
                                transitions[src_state] = to_states
                                all_states.add(src_state)
                                all_states.update(to_states)
                if transitions:
                    ordered_states = list(transitions.keys())
                    for targets in transitions.values():
                        for t in targets:
                            if t not in ordered_states:
                                ordered_states.append(t)
                    terminal = [s for s, targets in transitions.items() if not targets]
                    machines.append(
                        StateMachineInfo(
                            name=f"{type_name}.ALLOWED_TRANSITIONS",
                            service=svc,
                            states=ordered_states,
                            allowed_transitions=transitions,
                            terminal_states=terminal,
                            evidence=EvidenceSpan(
                                file_path=file_path,
                                line_start=sb.line_start,
                                line_end=sb.line_end,
                                detail=f"State transition table in {type_name}",
                            ),
                        )
                    )

    # Also parse Markdown `STATE_MACHINE` rules (e.g. `INITIATED -> AUTHORIZED -> CAPTURED -> SETTLED -> REFUNDED`).
    for br in business_rules:
        if "STATE_MACHINE" in br.rule_text or "->" in br.rule_text:
            if "STATE_MACHINE" in br.rule_text:
                chain_part = br.rule_text.split(":", 1)[-1]
                # Parse primary chain before parentheses.
                main_chain = chain_part.split("(", 1)[0]
                chain = [s.strip() for s in main_chain.split("->") if re.fullmatch(r"[A-Z][A-Z0-9_]+", s.strip())]
                if len(chain) >= 2:
                    all_states.update(chain)
                    trans: dict[str, list[str]] = {chain[i]: [chain[i + 1]] for i in range(len(chain) - 1)}
                    trans[chain[-1]] = []
                    machines.append(
                        StateMachineInfo(
                            name="DocumentedStateMachine",
                            service=br.service or "project",
                            states=chain,
                            allowed_transitions=trans,
                            terminal_states=[chain[-1]],
                            evidence=br.evidence,
                        )
                    )

    # Observe explicit transitions in service methods (`validateTransition(FROM, TO)`, `new SettlementRecord(..., STATUS, ...)`, etc.).
    for ctx in service_contexts.values():
        svc = ctx.info.name
        for type_name, (file_path, _, jt_dict) in ctx.java_types.items():
            jt = JavaTypeInfo.model_validate(jt_dict)
            for method in jt.methods:
                calls_validate = any(
                    "validatetransition" in c.method_name.lower() or "allowed_transitions" in c.arguments_raw.lower()
                    for c in method.calls
                )
                for call in method.calls:
                    if "validatetransition" in call.method_name.lower():
                        args = _split_args(call.arguments_raw)
                        if len(args) == 2:
                            m_from = _ENUM_CONST_QUALIFIED_RE.search(args[0])
                            m_to = _ENUM_CONST_QUALIFIED_RE.search(args[1])
                            if m_to:
                                observed.append(
                                    ObservedTransitionInfo(
                                        service=svc,
                                        class_name=type_name,
                                        method_name=method.name,
                                        from_state=m_from.group(2) if m_from else None,
                                        to_state=m_to.group(2),
                                        validated=True,
                                        evidence=EvidenceSpan(
                                            file_path=file_path,
                                            line_start=call.line_start,
                                            line_end=call.line_end,
                                            detail=f"{call.method_name}{call.arguments_raw}",
                                        ),
                                    )
                                )
                    if call.method_name.lower() in {"transition", "transitionto", "applytransition", "forcetransition"}:
                        args = _split_args(call.arguments_raw)
                        if len(args) == 2:
                            m_from = _ENUM_CONST_QUALIFIED_RE.search(args[0])
                            m_to = _ENUM_CONST_QUALIFIED_RE.search(args[1])
                            if m_from and m_to:
                                observed.append(
                                    ObservedTransitionInfo(
                                        service=svc,
                                        class_name=type_name,
                                        method_name=method.name,
                                        from_state=m_from.group(2),
                                        to_state=m_to.group(2),
                                        validated=calls_validate,
                                        evidence=EvidenceSpan(
                                            file_path=file_path,
                                            line_start=call.line_start,
                                            line_end=call.line_end,
                                            detail=f"{call.method_name}{call.arguments_raw}",
                                        ),
                                    )
                                )

    # Check Kafka producer status emissions against consumer target transitions on the same topic.
    schema_by_svc_name = {(e.service, e.name): e for e in events}
    ctx_by_name = {ctx.info.name: ctx for ctx in service_contexts.values()}

    producer_emitted_states: dict[tuple[str, str], tuple[str, EvidenceSpan, str]] = {}
    for prod in kafka_producers:
        p_ctx = ctx_by_name.get(prod.service)
        if not p_ctx or prod.class_name not in p_ctx.java_types:
            continue
        p_file, _, p_jt_dict = p_ctx.java_types[prod.class_name]
        p_jt = JavaTypeInfo.model_validate(p_jt_dict)
        p_method = next((m for m in p_jt.methods if m.name == prod.method_name), None)
        p_schema = schema_by_svc_name.get((prod.service, prod.event_type or ""))
        if not p_method or not p_schema:
            continue
        status_idx = next((i for i, f in enumerate(p_schema.fields) if f.name.lower() == "status"), None)
        if status_idx is None:
            continue
        for creation in p_method.object_creations:
            if _simple_name(creation.type_name) != p_schema.name:
                continue
            args = _split_args(creation.arguments_raw)
            if status_idx < len(args):
                arg = args[status_idx].strip()
                m_str = _PLAIN_STATE_STRING_RE.match(arg)
                m_enum = _ENUM_CONST_QUALIFIED_RE.search(arg)
                state_val = m_str.group(1) if m_str else (m_enum.group(2) if m_enum else None)
                if state_val:
                    producer_emitted_states[(prod.service, prod.topic)] = (
                        state_val,
                        EvidenceSpan(
                            file_path=p_file,
                            line_start=creation.line_start,
                            line_end=creation.line_end,
                            detail=f"Emits {p_schema.name} with status={state_val}",
                        ),
                        p_schema.name,
                    )

    for cons in kafka_consumers:
        c_ctx = ctx_by_name.get(cons.service)
        if not c_ctx or cons.class_name not in c_ctx.java_types:
            continue
        _, _, c_jt_dict = c_ctx.java_types[cons.class_name]
        c_jt = JavaTypeInfo.model_validate(c_jt_dict)
        c_method = next((m for m in c_jt.methods if m.name == cons.method_name), None)
        if not c_method:
            continue

        collab_fields = {
            f.name: _simple_name(f.field_type)
            for f in c_jt.fields
            if _simple_name(f.field_type) in c_ctx.java_types
        }
        target_state: str | None = None
        target_ev: EvidenceSpan | None = None
        validated = False
        for call in c_method.calls:
            if call.target in collab_fields:
                cname = collab_fields[call.target]
                cf, _, cjt_d = c_ctx.java_types[cname]
                cjt = JavaTypeInfo.model_validate(cjt_d)
                cm = next((m for m in cjt.methods if m.name == call.method_name), None)
                if cm:
                    validated = any("validatetransition" in sub.method_name.lower() for sub in cm.calls)
                    for sub in cm.calls:
                        if "validatetransition" in sub.method_name.lower():
                            args = _split_args(sub.arguments_raw)
                            if len(args) == 2:
                                m_to = _ENUM_CONST_QUALIFIED_RE.search(args[1])
                                if m_to:
                                    target_state = m_to.group(2)
                                    target_ev = EvidenceSpan(
                                        file_path=cf,
                                        line_start=sub.line_start,
                                        line_end=sub.line_end,
                                        detail=f"{sub.method_name}{sub.arguments_raw}",
                                    )
                    if target_state is None:
                        for cr in cm.object_creations:
                            for arg in _split_args(cr.arguments_raw):
                                m_e = _ENUM_CONST_QUALIFIED_RE.search(arg)
                                if m_e and m_e.group(2) in all_states:
                                    target_state = m_e.group(2)
                                    target_ev = EvidenceSpan(
                                        file_path=cf,
                                        line_start=cr.line_start,
                                        line_end=cr.line_end,
                                        detail=f"new {cr.type_name}{cr.arguments_raw}",
                                    )

        if target_state and target_ev:
            for (p_svc, p_topic), (emitted_state, _p_ev, ev_name) in producer_emitted_states.items():
                if p_topic == cons.topic:
                    observed.append(
                        ObservedTransitionInfo(
                            service=cons.service,
                            class_name=cons.class_name,
                            method_name=cons.method_name,
                            topic=cons.topic,
                            event_name=ev_name,
                            from_state=emitted_state,
                            to_state=target_state,
                            validated=validated,
                            evidence=target_ev,
                        )
                    )

    return machines, observed


def extract_ordering_facts(
    service_contexts: dict[str, Any],
    kafka_producers: list[KafkaProducerInfo],
    kafka_consumers: list[KafkaConsumerInfo],
    business_rules: list[BusinessRuleInfo],
    events: list[EventSchemaInfo],
) -> tuple[
    list[EventOrderingRuleInfo],
    list[ObservedEventEmissionInfo],
    list[ConsumerOrderingCheckInfo],
]:
    """Extract documented topic ordering, emission sequences, and consumer sequence guards."""
    rules: list[EventOrderingRuleInfo] = []
    for br in business_rules:
        if "EVENT_ORDERING" in br.rule_text:
            body = br.rule_text.split(":", 1)[-1]
            topics = [
                re.sub(r"\([^)]*\)", "", part).strip().strip("` .,:;")
                for part in body.split("->")
            ]
            topics = [t for t in topics if t]
            if len(topics) >= 2:
                rules.append(
                    EventOrderingRuleInfo(
                        ordered_topics=topics,
                        source_file=br.source_file,
                        evidence=br.evidence,
                    )
                )

    ctx_by_name = {ctx.info.name: ctx for ctx in service_contexts.values()}
    schema_by_svc_name = {(e.service, e.name): e for e in events}
    emissions: list[ObservedEventEmissionInfo] = []

    for prod in kafka_producers:
        p_ctx = ctx_by_name.get(prod.service)
        seq_num: int | None = None
        ev = prod.evidence[0] if prod.evidence else EvidenceSpan(file_path="", line_start=1, line_end=1)
        if p_ctx and prod.class_name in p_ctx.java_types:
            p_file, _, p_jt_dict = p_ctx.java_types[prod.class_name]
            p_jt = JavaTypeInfo.model_validate(p_jt_dict)
            p_method = next((m for m in p_jt.methods if m.name == prod.method_name), None)
            p_schema = schema_by_svc_name.get((prod.service, prod.event_type or ""))
            if p_method and p_schema:
                seq_idx = next(
                    (i for i, f in enumerate(p_schema.fields) if "sequence" in f.name.lower()),
                    None,
                )
                if seq_idx is not None:
                    for cr in p_method.object_creations:
                        if _simple_name(cr.type_name) == p_schema.name:
                            args = _split_args(cr.arguments_raw)
                            if seq_idx < len(args) and args[seq_idx].strip().isdigit():
                                seq_num = int(args[seq_idx].strip())
                                ev = EvidenceSpan(
                                    file_path=p_file,
                                    line_start=cr.line_start,
                                    line_end=cr.line_end,
                                    detail=f"Emits {p_schema.name} on {prod.topic} with sequenceNumber={seq_num}",
                                )
        emissions.append(
            ObservedEventEmissionInfo(
                service=prod.service,
                class_name=prod.class_name,
                method_name=prod.method_name,
                topic=prod.topic,
                event_type=prod.event_type,
                sequence_number=seq_num,
                evidence=ev,
            )
        )

    checks: list[ConsumerOrderingCheckInfo] = []
    for cons in kafka_consumers:
        c_ctx = ctx_by_name.get(cons.service)
        if not c_ctx or cons.class_name not in c_ctx.java_types:
            continue
        c_file, _, c_jt_dict = c_ctx.java_types[cons.class_name]
        c_jt = JavaTypeInfo.model_validate(c_jt_dict)
        c_method = next((m for m in c_jt.methods if m.name == cons.method_name), None)
        if not c_method:
            continue
        collab_fields = {
            f.name: _simple_name(f.field_type)
            for f in c_jt.fields
            if _simple_name(f.field_type) in c_ctx.java_types
        }
        checks_prior = False
        checks_seq = False
        check_ev = cons.evidence[0]
        methods_inspected = [(c_file, c_method)]
        for call in c_method.calls:
            if call.target in collab_fields:
                cf, _, cjt_d = c_ctx.java_types[collab_fields[call.target]]
                cjt = JavaTypeInfo.model_validate(cjt_d)
                cm = next((m for m in cjt.methods if m.name == call.method_name), None)
                if cm:
                    methods_inspected.append((cf, cm))
                    check_ev = EvidenceSpan(
                        file_path=cf,
                        line_start=cm.line_start,
                        line_end=cm.line_end,
                        detail=f"Consumer handler {cjt.name}.{cm.name}",
                    )

        for _, m in methods_inspected:
            for cond in m.conditions:
                expr_low = cond.expression.lower()
                if ("existing == null" in expr_low or "== null" in expr_low) and cond.throws_exception:
                    checks_prior = True
                if "sequencenumber" in expr_low or "sequence" in expr_low:
                    checks_seq = True

        checks.append(
            ConsumerOrderingCheckInfo(
                service=cons.service,
                topic=cons.topic,
                event_type=cons.event_type,
                checks_prior_record=checks_prior,
                checks_sequence=checks_seq,
                evidence=check_ev,
            )
        )

    return rules, emissions, checks


def extract_idempotency_links(
    event_links: list[EventLinkInfo],
    kafka_producers: list[KafkaProducerInfo],
    kafka_consumers: list[KafkaConsumerInfo],
    events: list[EventSchemaInfo],
    service_contexts: dict[str, Any],
) -> list[IdempotencyLinkInfo]:
    """Inspect producer idempotency fields and consumer deduplication guards across financial links."""
    ctx_by_name = {ctx.info.name: ctx for ctx in service_contexts.values()}
    schema_map = {(e.service, e.name, e.role): e for e in events}
    prod_map = {(p.service, p.topic): p for p in kafka_producers}
    cons_map = {(c.service, c.topic): c for c in kafka_consumers}

    results: list[IdempotencyLinkInfo] = []
    for link in event_links:
        prod = prod_map.get((link.producer_service, link.topic))
        cons = cons_map.get((link.consumer_service, link.topic))
        if not prod or not cons:
            continue

        p_schema = schema_map.get((link.producer_service, link.producer_event or "", "producer"))
        c_schema = schema_map.get((link.consumer_service, link.consumer_event or "", "consumer"))
        schema = p_schema or c_schema
        idem_field = None
        idem_ev: EvidenceSpan | None = None
        if schema:
            for fld in schema.fields:
                if fld.name.lower() in _IDEMPOTENCY_FIELD_NAMES:
                    idem_field = fld.name
                    idem_ev = fld.evidence
                    break

        topic_low = link.topic.lower()
        is_financial = any(
            kw in topic_low or kw in (link.producer_event or "").lower() or kw in link.consumer_service.lower()
            for kw in ("payment", "settlement", "refund", "ledger", "payout")
        )

        has_guard = False
        guard_detail: str | None = None
        cons_ev = cons.evidence[0]

        c_ctx = ctx_by_name.get(link.consumer_service)
        if c_ctx and cons.class_name in c_ctx.java_types:
            c_file, _, c_jt_dict = c_ctx.java_types[cons.class_name]
            c_jt = JavaTypeInfo.model_validate(c_jt_dict)
            c_method = next((m for m in c_jt.methods if m.name == cons.method_name), None)
            if c_method:
                collab_fields = {
                    f.name: _simple_name(f.field_type)
                    for f in c_jt.fields
                    if _simple_name(f.field_type) in c_ctx.java_types
                }
                to_scan = [(c_file, c_jt.name, c_method)]
                for call in c_method.calls:
                    if call.target in collab_fields:
                        cf, _, cjt_d = c_ctx.java_types[collab_fields[call.target]]
                        cjt = JavaTypeInfo.model_validate(cjt_d)
                        cm = next((m for m in cjt.methods if m.name == call.method_name), None)
                        if cm:
                            to_scan.append((cf, cjt.name, cm))
                            cons_ev = EvidenceSpan(
                                file_path=cf,
                                line_start=cm.line_start,
                                line_end=cm.line_end,
                                detail=f"{cjt.name}.{cm.name}",
                            )
                for cf, _, m in to_scan:
                    for cond in m.conditions:
                        el = cond.expression.lower()
                        if (
                            ("idempot" in el or "processed" in el or "dedup" in el or "existsby" in el)
                            and (cond.returns_early or cond.throws_exception)
                        ):
                            has_guard = True
                            guard_detail = cond.expression
                            cons_ev = EvidenceSpan(
                                file_path=cf,
                                line_start=cond.line_start,
                                line_end=cond.line_end,
                                detail=f"Deduplication guard: {cond.expression}",
                            )
                            break

        results.append(
            IdempotencyLinkInfo(
                topic=link.topic,
                producer_service=link.producer_service,
                consumer_service=link.consumer_service,
                event_type=link.producer_event or link.consumer_event,
                producer_idempotency_field=idem_field,
                consumer_has_dedup_guard=has_guard,
                consumer_dedup_detail=guard_detail,
                is_mutating_financial=is_financial,
                producer_evidence=idem_ev,
                consumer_evidence=cons_ev,
            )
        )
    return results


def _infer_id_token(expr: str) -> str | None:
    """Extract an identifier token ending in 'Id' from an argument expression."""
    # Check getter calls or identifiers such as `record.stationId()`, `event.getSessionId()`, `stationId`.
    m_all = re.findall(r"\b(?:get)?([A-Za-z][A-Za-z0-9]*Id)\b", expr)
    if not m_all:
        return None
    raw = m_all[-1]
    return raw[0].lower() + raw[1:]


def extract_relationship_usages(
    service_contexts: dict[str, Any],
) -> list[RelationshipUsageInfo]:
    """Inspect constructor args and lookup calls passing *Id references across entities."""
    usages: list[RelationshipUsageInfo] = []
    for ctx in service_contexts.values():
        svc = ctx.info.name
        type_fields: dict[str, tuple[list[str], EvidenceSpan, dict[str, EvidenceSpan]]] = {}
        for tname, (fpath, _, jt_dict) in ctx.java_types.items():
            jt = JavaTypeInfo.model_validate(jt_dict)
            non_static = [f for f in jt.fields if "static" not in f.modifiers]
            f_names = [f.name for f in non_static]
            f_evs = {
                f.name: EvidenceSpan(
                    file_path=fpath,
                    line_start=f.line_start,
                    line_end=f.line_end,
                    detail=f"{tname}.{f.name}",
                )
                for f in non_static
            }
            type_fields[tname] = (
                f_names,
                EvidenceSpan(file_path=fpath, line_start=jt.line_start, line_end=jt.line_end),
                f_evs,
            )

        for tname, (fpath, _, jt_dict) in ctx.java_types.items():
            jt = JavaTypeInfo.model_validate(jt_dict)
            for method in jt.methods:
                for cr in method.object_creations:
                    simple_t = _simple_name(cr.type_name)
                    if simple_t not in type_fields:
                        continue
                    f_names, _, f_evs = type_fields[simple_t]
                    args = _split_args(cr.arguments_raw)
                    for idx, arg_expr in enumerate(args):
                        if idx >= len(f_names):
                            break
                        target_f = f_names[idx]
                        if not target_f.endswith("Id"):
                            continue
                        if '"' in arg_expr and "+" in arg_expr:
                            continue
                        passed_id = _infer_id_token(arg_expr)
                        if passed_id:
                            usages.append(
                                RelationshipUsageInfo(
                                    service=svc,
                                    class_name=tname,
                                    method_name=method.name,
                                    target_type=simple_t,
                                    target_field=target_f,
                                    passed_expression=arg_expr.strip(),
                                    inferred_source_field=passed_id,
                                    evidence=EvidenceSpan(
                                        file_path=fpath,
                                        line_start=cr.line_start,
                                        line_end=cr.line_end,
                                        detail=f"new {simple_t}(..., {target_f} <- {arg_expr.strip()})",
                                    ),
                                    schema_evidence=f_evs.get(target_f),
                                )
                            )
                for call in method.calls:
                    m_lookup = re.match(r"^(?:findBy|getBy|lookupBy)([A-Z][A-Za-z0-9]*Id)$", call.method_name)
                    if m_lookup:
                        target_raw = m_lookup.group(1)
                        target_f = target_raw[0].lower() + target_raw[1:]
                        args = _split_args(call.arguments_raw)
                        if args:
                            if '"' in args[0] and "+" in args[0]:
                                continue
                            passed_id = _infer_id_token(args[0])
                            if passed_id:
                                usages.append(
                                    RelationshipUsageInfo(
                                        service=svc,
                                        class_name=tname,
                                        method_name=method.name,
                                        target_type=call.target or tname,
                                        target_field=target_f,
                                        passed_expression=args[0].strip(),
                                        inferred_source_field=passed_id,
                                        evidence=EvidenceSpan(
                                            file_path=fpath,
                                            line_start=call.line_start,
                                            line_end=call.line_end,
                                            detail=f"{call.method_name}({args[0].strip()})",
                                        ),
                                        schema_evidence=None,
                                    )
                                )
    return usages


def extract_invariant_rules_and_checks(
    inventory: IngestionInventory,
    service_contexts: dict[str, Any],
    business_rules: list[BusinessRuleInfo],
    kafka_consumers: list[KafkaConsumerInfo],
) -> tuple[list[BusinessInvariantRuleInfo], list[ObservedInvariantCheckInfo]]:
    """Extract business invariants (Markdown + SQL CHECK) and Java refund guard checks."""
    inv_rules: list[BusinessInvariantRuleInfo] = []

    for br in business_rules:
        txt = br.rule_text
        if "INVARIANT" in txt or ("refund" in txt.lower() and "captured" in txt.lower() and "<=" in txt):
            inv_rules.append(
                BusinessInvariantRuleInfo(
                    name="refund_within_captured",
                    lhs_field="refundAmount",
                    operator="<=",
                    rhs_field="capturedAmount",
                    source_file=br.source_file,
                    service=br.service,
                    evidence=br.evidence,
                )
            )

    for f in inventory.files:
        if f.file_type != "sql" or f.parsed.parse_error is not None:
            continue
        for tbl in f.parsed.data.get("tables") or []:
            for con in tbl.get("constraints") or []:
                m = _SQL_CHECK_REFUND_RE.search(con)
                if m:
                    inv_rules.append(
                        BusinessInvariantRuleInfo(
                            name=f"sql_check_{tbl['table_name']}",
                            lhs_field=m.group(1),
                            operator=m.group(2),
                            rhs_field=m.group(3),
                            source_file=f.path,
                            service=None,
                            evidence=EvidenceSpan(
                                file_path=f.path,
                                line_start=int(tbl.get("line_start") or 1),
                                line_end=int(tbl.get("line_end") or 1),
                                detail=con,
                            ),
                        )
                    )

    ctx_by_name = {ctx.info.name: ctx for ctx in service_contexts.values()}
    checks: list[ObservedInvariantCheckInfo] = []
    seen_checks: set[tuple[str, str, str]] = set()

    def _has_guard_on_method(method: JavaMethodInfo) -> tuple[bool, str]:
        for cond in method.conditions:
            el = cond.expression.lower()
            has_refund_ref = "refund" in el
            has_captured_ref = "captured" in el or "amountpaise" in el or "existing.amount" in el
            is_upper_bound = (
                (".compareto(" in el and ("> 0" in el or ">= 0" in el or "<= 0" in el))
                or ">" in el
                or "<=" in el
            )
            if has_refund_ref and has_captured_ref and is_upper_bound and cond.throws_exception:
                return True, f"Enforces invariant: {cond.expression}"
        return False, "No refund <= captured invariant check found"

    for cons in kafka_consumers:
        if "refund" not in cons.topic.lower() and "refund" not in (cons.event_type or "").lower():
            continue
        c_ctx = ctx_by_name.get(cons.service)
        if not c_ctx or cons.class_name not in c_ctx.java_types:
            continue
        cf, _, c_jt_dict = c_ctx.java_types[cons.class_name]
        c_jt = JavaTypeInfo.model_validate(c_jt_dict)
        c_method = next((m for m in c_jt.methods if m.name == cons.method_name), None)
        if not c_method:
            continue

        collab_fields = {
            f.name: _simple_name(f.field_type)
            for f in c_jt.fields
            if _simple_name(f.field_type) in c_ctx.java_types
        }
        has_guard, guard_detail = _has_guard_on_method(c_method)
        target_cls = cons.class_name
        target_method = cons.method_name
        target_ev = EvidenceSpan(
            file_path=cf,
            line_start=c_method.line_start,
            line_end=c_method.line_end,
            detail=f"{cons.class_name}.{cons.method_name}",
        )

        for call in c_method.calls:
            if call.target in collab_fields:
                cname = collab_fields[call.target]
                sf, _, sjt_dict = c_ctx.java_types[cname]
                sjt = JavaTypeInfo.model_validate(sjt_dict)
                sm = next((m for m in sjt.methods if m.name == call.method_name), None)
                if sm:
                    target_cls = cname
                    target_method = sm.name
                    target_ev = EvidenceSpan(
                        file_path=sf,
                        line_start=sm.line_start,
                        line_end=sm.line_end,
                        detail=f"{cname}.{sm.name}",
                    )
                    svc_guard, svc_detail = _has_guard_on_method(sm)
                    if svc_guard:
                        has_guard = True
                        guard_detail = svc_detail
                        break

        key = (cons.service, target_cls, target_method)
        if key not in seen_checks:
            seen_checks.add(key)
            checks.append(
                ObservedInvariantCheckInfo(
                    service=cons.service,
                    class_name=target_cls,
                    method_name=target_method,
                    topic=cons.topic,
                    domain_kind="refund_within_captured",
                    has_refund_captured_guard=has_guard,
                    guard_detail=guard_detail,
                    evidence=target_ev,
                )
            )

    return inv_rules, checks
