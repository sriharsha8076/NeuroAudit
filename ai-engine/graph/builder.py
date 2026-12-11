"""Build NeuroAudit's Neo4j property graph from an extracted ProjectModel."""

from __future__ import annotations

import hashlib
import re
from collections import Counter

from graph.models import (
    EdgeType,
    GraphEdge,
    GraphNode,
    NodeLabel,
    ProjectKnowledgeGraph,
)
from project_intelligence.models import EvidenceSpan, ProjectModel


def _node_id(project_id: str, label: NodeLabel, key: str) -> str:
    safe_key = re.sub(r"[^a-zA-Z0-9_.:/-]", "_", key)[:64] or "node"
    digest = hashlib.sha256(f"{project_id}|{label}|{key}".encode("utf-8")).hexdigest()[:8]
    return f"{label.lower()}:{project_id}:{safe_key}:{digest}"


def _ev_props(ev: EvidenceSpan | None) -> dict[str, str | int]:
    if ev is None:
        return {}
    return {
        "file_path": ev.file_path,
        "line_start": ev.line_start,
        "line_end": ev.line_end,
    }


def build_knowledge_graph(
    model: ProjectModel,
    *,
    project_id: str | None = None,
) -> ProjectKnowledgeGraph:
    """Convert an extracted ProjectModel into nodes/edges conforming to AGENTS.md schema."""
    pid = project_id or model.project_id or "default"
    nodes: dict[str, GraphNode] = {}
    edges: dict[tuple[str, str, str, str], GraphEdge] = {}

    def add_node(
        label: NodeLabel,
        key: str,
        name: str,
        props: dict[str, object] | None = None,
    ) -> str:
        nid = _node_id(pid, label, key)
        merged = dict(props or {})
        if nid in nodes:
            existing = nodes[nid]
            for k, v in merged.items():
                if v is not None and (k not in existing.properties or existing.properties[k] is None):
                    existing.properties[k] = v
            return nid
        nodes[nid] = GraphNode(
            node_id=nid,
            project_id=pid,
            label=label,
            name=name,
            properties=merged,
        )
        return nid

    def add_edge(
        source_id: str,
        rel_type: EdgeType,
        target_id: str,
        props: dict[str, object] | None = None,
        variant: str = "",
    ) -> None:
        ekey = (source_id, rel_type, target_id, variant)
        if ekey not in edges:
            edges[ekey] = GraphEdge(
                project_id=pid,
                source_id=source_id,
                target_id=target_id,
                rel_type=rel_type,
                properties=dict(props or {}),
            )

    # Track Service nodes and Event nodes cleanly so producer and consumer share Event nodes by topic.
    svc_ids: dict[str, str] = {}
    event_ids_by_topic: dict[str, str] = {}
    field_ids_by_topic_name: dict[tuple[str, str], str] = {}

    def ensure_service(svc_name: str) -> str:
        if svc_name not in svc_ids:
            svc_ids[svc_name] = add_node("Service", svc_name, svc_name, {"service": svc_name})
        return svc_ids[svc_name]

    def ensure_event(topic: str, event_name: str | None = None) -> str:
        if topic not in event_ids_by_topic:
            event_ids_by_topic[topic] = add_node(
                "Event",
                topic,
                topic,
                {"topic": topic, "event_name": event_name or topic},
            )
        elif event_name:
            ev_node = nodes[event_ids_by_topic[topic]]
            if ev_node.properties.get("event_name") == topic:
                ev_node.properties["event_name"] = event_name
        return event_ids_by_topic[topic]

    def ensure_field(
        topic: str,
        field_name: str,
        props: dict[str, object] | None = None,
    ) -> str:
        fkey = (topic, field_name)
        if fkey not in field_ids_by_topic_name:
            fid = add_node(
                "Field",
                f"{topic}.{field_name}",
                field_name,
                {"topic": topic, "field_name": field_name, **(props or {})},
            )
            field_ids_by_topic_name[fkey] = fid
            ev_id = ensure_event(topic)
            add_edge(ev_id, "CONTAINS", fid, {"topic": topic})
        elif props:
            fnode = nodes[field_ids_by_topic_name[fkey]]
            for k, v in props.items():
                if v is not None and k not in fnode.properties:
                    fnode.properties[k] = v
        return field_ids_by_topic_name[fkey]

    def ensure_unit(unit_name: str) -> str:
        return add_node("Unit", unit_name.lower(), unit_name, {"symbol": unit_name})

    # 1. Services
    for svc in model.services:
        ev = svc.evidence[0] if svc.evidence else None
        svc_ids[svc.name] = add_node(
            "Service",
            svc.name,
            svc.name,
            {
                "service": svc.name,
                "root_path": svc.root_path,
                "port": svc.port,
                "artifact_id": svc.artifact_id,
                **_ev_props(ev),
            },
        )

    # Lookup event field schemas by (service, event_name).
    schema_by_svc_event = {(e.service, e.name): e for e in model.events}

    # 2. Service -[:PRODUCES]-> Event (+ Event -[:CONTAINS]-> Field -[:HAS_UNIT]-> Unit)
    for prod in model.kafka_producers:
        sid = ensure_service(prod.service)
        eid = ensure_event(prod.topic, prod.event_type)
        p_ev = prod.evidence[0] if prod.evidence else None
        add_edge(
            sid,
            "PRODUCES",
            eid,
            {
                "class_name": prod.class_name,
                "method_name": prod.method_name,
                "topic": prod.topic,
                "event_type": prod.event_type or "",
                **_ev_props(p_ev),
            },
            variant=f"{prod.class_name}.{prod.method_name}",
        )
        schema = schema_by_svc_event.get((prod.service, prod.event_type or ""))
        if schema:
            for fld in schema.fields:
                fid = ensure_field(
                    prod.topic,
                    fld.name,
                    {"field_type": fld.field_type, **_ev_props(fld.evidence)},
                )
                unit_val = prod.field_units.get(fld.name) or fld.inferred_unit
                if unit_val:
                    uid = ensure_unit(unit_val)
                    add_edge(
                        fid,
                        "HAS_UNIT",
                        uid,
                        {"role": "producer", "service": prod.service, **_ev_props(fld.evidence)},
                        variant=f"producer:{prod.service}:{unit_val}",
                    )
        for fname, unit_val in prod.field_units.items():
            fid = ensure_field(prod.topic, fname)
            uid = ensure_unit(unit_val)
            sig_ev = next((s.evidence for s in prod.unit_signals if s.field_name == fname), p_ev)
            add_edge(
                fid,
                "HAS_UNIT",
                uid,
                {"role": "producer", "service": prod.service, **_ev_props(sig_ev)},
                variant=f"producer:{prod.service}:{unit_val}",
            )

    # 3. Service -[:CONSUMES]-> Event (+ Consumer field units)
    for cons in model.kafka_consumers:
        sid = ensure_service(cons.service)
        eid = ensure_event(cons.topic, cons.event_type)
        c_ev = cons.evidence[0] if cons.evidence else None
        add_edge(
            sid,
            "CONSUMES",
            eid,
            {
                "class_name": cons.class_name,
                "method_name": cons.method_name,
                "topic": cons.topic,
                "event_type": cons.event_type or "",
                "group_id": cons.group_id or "",
                **_ev_props(c_ev),
            },
            variant=f"{cons.class_name}.{cons.method_name}",
        )
        schema = schema_by_svc_event.get((cons.service, cons.event_type or ""))
        if schema:
            for fld in schema.fields:
                fid = ensure_field(
                    cons.topic,
                    fld.name,
                    {"field_type": fld.field_type, **_ev_props(fld.evidence)},
                )
                unit_val = cons.field_units.get(fld.name) or fld.inferred_unit
                if unit_val:
                    uid = ensure_unit(unit_val)
                    add_edge(
                        fid,
                        "HAS_UNIT",
                        uid,
                        {"role": "consumer", "service": cons.service, **_ev_props(fld.evidence)},
                        variant=f"consumer:{cons.service}:{unit_val}",
                    )
        for fname, unit_val in cons.field_units.items():
            fid = ensure_field(cons.topic, fname)
            uid = ensure_unit(unit_val)
            sig_ev = next((s.evidence for s in cons.unit_signals if s.field_name == fname), c_ev)
            add_edge(
                fid,
                "HAS_UNIT",
                uid,
                {"role": "consumer", "service": cons.service, **_ev_props(sig_ev)},
                variant=f"consumer:{cons.service}:{unit_val}",
            )

    # Ensure shared fields and timezone annotations from EventLinks / TimezoneLinks also link cleanly.
    for link in model.event_links:
        for fc in link.shared_fields:
            fid = ensure_field(
                link.topic,
                fc.field_name,
                {"producer_unit": fc.producer_unit, "consumer_unit": fc.consumer_unit},
            )
            if fc.producer_unit:
                uid = ensure_unit(fc.producer_unit)
                ev = fc.producer_signals[0].evidence if fc.producer_signals else None
                add_edge(
                    fid,
                    "HAS_UNIT",
                    uid,
                    {"role": "producer", "service": link.producer_service, **_ev_props(ev)},
                    variant=f"producer:{link.producer_service}:{fc.producer_unit}",
                )
            if fc.consumer_unit:
                uid = ensure_unit(fc.consumer_unit)
                ev = fc.consumer_signals[0].evidence if fc.consumer_signals else None
                add_edge(
                    fid,
                    "HAS_UNIT",
                    uid,
                    {"role": "consumer", "service": link.consumer_service, **_ev_props(ev)},
                    variant=f"consumer:{link.consumer_service}:{fc.consumer_unit}",
                )

    for tz_link in model.timezone_links:
        fid = ensure_field(tz_link.topic, tz_link.field_name)
        if tz_link.producer_timezone:
            uid = ensure_unit(tz_link.producer_timezone)
            ev = tz_link.producer_signals[0].evidence if tz_link.producer_signals else None
            add_edge(
                fid,
                "HAS_UNIT",
                uid,
                {"role": "producer_timezone", "service": tz_link.producer_service, **_ev_props(ev)},
                variant=f"producer:{tz_link.producer_service}:{tz_link.producer_timezone}",
            )
        if tz_link.consumer_timezone:
            uid = ensure_unit(tz_link.consumer_timezone)
            ev = tz_link.consumer_signals[0].evidence if tz_link.consumer_signals else None
            add_edge(
                fid,
                "HAS_UNIT",
                uid,
                {"role": "consumer_timezone", "service": tz_link.consumer_service, **_ev_props(ev)},
                variant=f"consumer:{tz_link.consumer_service}:{tz_link.consumer_timezone}",
            )

    # 4. Service -[:USES]-> DatabaseTable
    for tbl in model.database_tables:
        sid = ensure_service(tbl.service)
        tid = add_node(
            "DatabaseTable",
            f"{tbl.service}.{tbl.table_name}",
            tbl.table_name,
            {
                "table_name": tbl.table_name,
                "service": tbl.service,
                "source": tbl.source,
                "columns": ", ".join(tbl.columns),
                **_ev_props(tbl.evidence),
            },
        )
        add_edge(
            sid,
            "USES",
            tid,
            {"source": tbl.source, **_ev_props(tbl.evidence)},
            variant=tbl.source,
        )

    # 5. API -[:CALLS]-> Service (REST endpoints + outbound ServiceApiCalls)
    for ep in model.endpoints:
        sid = ensure_service(ep.service)
        api_name = f"{ep.method} {ep.path}"
        aid = add_node(
            "API",
            f"{ep.service}:{api_name}",
            api_name,
            {
                "method": ep.method,
                "path": ep.path,
                "service": ep.service,
                "handler_class": ep.handler_class or "",
                "handler_method": ep.handler_method or "",
                "source": ep.source,
                **_ev_props(ep.evidence),
            },
        )
        add_edge(
            aid,
            "CALLS",
            sid,
            {"kind": "endpoint_handler", "source_service": "external", **_ev_props(ep.evidence)},
            variant="endpoint_handler",
        )

    for call in model.api_calls:
        target_svc = call.target_service or call.source_service
        sid = ensure_service(target_svc)
        api_label = f"{call.client_kind} {call.target_expression}"
        aid = add_node(
            "API",
            f"outbound:{call.source_service}:{api_label}",
            api_label,
            {
                "client_kind": call.client_kind,
                "source_service": call.source_service,
                "target_service": target_svc,
                "target_expression": call.target_expression,
                **_ev_props(call.evidence),
            },
        )
        add_edge(
            aid,
            "CALLS",
            sid,
            {
                "kind": "outbound_client",
                "source_service": call.source_service,
                **_ev_props(call.evidence),
            },
            variant=f"outbound:{call.source_service}",
        )

    # Helper to attach Rule -[:CONSTRAINS]-> Field by matching field names or topic/domain keywords.
    all_fields_list = [
        (topic, fname, fid) for (topic, fname), fid in field_ids_by_topic_name.items()
    ]

    def link_rule_to_fields(
        rid: str,
        target_field_hints: set[str],
        target_topics: set[str] | None = None,
        rule_ev: EvidenceSpan | None = None,
    ) -> None:
        matched_any = False
        for topic, fname, fid in all_fields_list:
            if target_topics and topic not in target_topics:
                continue
            fl = fname.lower()
            if any(h == fl or h in fl for h in target_field_hints):
                add_edge(rid, "CONSTRAINS", fid, {**_ev_props(rule_ev)}, variant=f"{topic}.{fname}")
                matched_any = True
        if not matched_any and target_topics:
            for topic, _fname, fid in all_fields_list:
                if topic in target_topics:
                    add_edge(rid, "CONSTRAINS", fid, {**_ev_props(rule_ev)}, variant=topic)
                    break

    # 6. Rule -[:CONSTRAINS]-> Field (Invariant rules, ordering rules, state machines, markdown rules)
    for idx, inv in enumerate(model.invariant_rules):
        rid = add_node(
            "Rule",
            f"inv:{inv.name}:{idx}",
            f"{inv.name} ({inv.lhs_field} {inv.operator} {inv.rhs_field})",
            {
                "rule_kind": "invariant",
                "lhs_field": inv.lhs_field,
                "operator": inv.operator,
                "rhs_field": inv.rhs_field,
                "source_file": inv.source_file,
                **_ev_props(inv.evidence),
            },
        )
        hints = {inv.lhs_field.lower(), inv.rhs_field.lower(), "refundamount", "amount"}
        link_rule_to_fields(rid, hints, rule_ev=inv.evidence)

    for idx, ord_rule in enumerate(model.event_ordering_rules):
        rid = add_node(
            "Rule",
            f"ord:{idx}:{ord_rule.source_file}",
            "EVENT_ORDERING: " + " -> ".join(ord_rule.ordered_topics),
            {
                "rule_kind": "event_ordering",
                "ordered_topics": ", ".join(ord_rule.ordered_topics),
                "source_file": ord_rule.source_file,
                **_ev_props(ord_rule.evidence),
            },
        )
        link_rule_to_fields(
            rid,
            {"sequencenumber", "sequence"},
            target_topics=set(ord_rule.ordered_topics),
            rule_ev=ord_rule.evidence,
        )

    for sm in model.state_machines:
        rid = add_node(
            "Rule",
            f"sm:{sm.service}:{sm.name}",
            f"STATE_MACHINE: {sm.name}",
            {
                "rule_kind": "state_machine",
                "service": sm.service,
                "states": ", ".join(sm.states),
                **_ev_props(sm.evidence),
            },
        )
        link_rule_to_fields(rid, {"status"}, rule_ev=sm.evidence)

    _TAG_FIELD_MAP = {
        "energy_unit": {"energy", "unit"},
        "currency_unit": {"amount", "refundamount", "currencyunit"},
        "timezone": {"capturedat", "requestedat", "timestamp", "timezone"},
        "idempotency": {"eventid", "idempotencykey"},
        "relationship": {"sessionid", "paymentid", "stationid"},
    }
    _RULE_FIELD_KEYWORDS = (
        ("energy", {"energy", "unit"}),
        ("currency", {"amount", "refundamount", "currencyunit"}),
        ("paise", {"amount", "refundamount", "currencyunit"}),
        ("rupee", {"amount", "refundamount", "currencyunit"}),
        ("timezone", {"capturedat", "requestedat", "timestamp", "timezone"}),
        ("utc", {"capturedat", "requestedat", "timestamp", "timezone"}),
        ("idempot", {"eventid", "idempotencykey"}),
        ("relationship", {"sessionid", "paymentid", "stationid"}),
    )
    for idx, br in enumerate(model.business_rules):
        cleaned = br.rule_text.replace("**", "").replace("`", "").strip()
        low = cleaned.lower()
        if any(tag in low for tag in ("state_machine", "event_ordering", "invariant")):
            continue
        # Focus on explicit domain rule files or uppercase-tagged policy statements.
        raw_prefix = cleaned.split(":", 1)[0].strip("-* ").strip()
        is_tagged = bool(re.fullmatch(r"[A-Z][A-Z0-9_]{2,}", raw_prefix))
        is_rule_doc = "rule" in br.source_file.lower() or is_tagged
        if not is_rule_doc:
            continue

        matched_hints: set[str] = set()
        if is_tagged and raw_prefix.lower() in _TAG_FIELD_MAP:
            matched_hints.update(_TAG_FIELD_MAP[raw_prefix.lower()])
        else:
            for kw, fhints in _RULE_FIELD_KEYWORDS:
                if re.search(rf"\b{re.escape(kw)}\b", low):
                    matched_hints.update(fhints)
        if not matched_hints:
            continue
        short_label = raw_prefix if is_tagged else f"rule_{idx}"
        rid = add_node(
            "Rule",
            f"docrule:{idx}:{short_label}",
            f"{short_label}: {cleaned[:96]}",
            {
                "rule_kind": "business_rule",
                "rule_text": cleaned,
                "source_file": br.source_file,
                **_ev_props(br.evidence),
            },
        )
        link_rule_to_fields(rid, matched_hints, rule_ev=br.evidence)

    node_list = list(nodes.values())
    edge_list = list(edges.values())
    node_counts = dict(Counter(n.label for n in node_list))
    edge_counts = dict(Counter(e.rel_type for e in edge_list))

    return ProjectKnowledgeGraph(
        project_id=pid,
        nodes=node_list,
        edges=edge_list,
        node_counts_by_label=node_counts,
        edge_counts_by_type=edge_counts,
    )
