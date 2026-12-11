"""Structure-aware chunking for Java code, configs, schemas, SQL, and Markdown."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path
import uuid

from ingestion.ingestor import IngestedFileEntry, IngestionInventory
from parsers.models import JavaTypeInfo
from project_intelligence.models import ProjectModel
from retrieval.models import ChunkKind, DocumentChunk, HistoricalIncident, PipelineKind


def _make_chunk_id(
    project_id: str,
    file_path: str,
    line_start: int,
    line_end: int,
    chunk_kind: str,
    symbol_name: str | None,
) -> str:
    raw = f"{project_id}|{file_path}|{line_start}|{line_end}|{chunk_kind}|{symbol_name or ''}"
    return str(uuid.uuid5(uuid.NAMESPACE_URL, raw))


def _slice_lines(lines: list[str], line_start: int, line_end: int) -> str:
    if not lines:
        return ""
    s = max(1, line_start) - 1
    e = min(len(lines), max(line_start, line_end))
    return "\n".join(lines[s:e])


def _resolve_service_name(file_path: str, model: ProjectModel | None) -> str:
    norm = Path(file_path).as_posix()
    if model is not None:
        best_name = None
        best_len = -1
        for svc in model.services:
            root = svc.root_path
            if root == ".":
                if best_len < 0:
                    best_name = svc.name
                    best_len = 0
            elif norm == root or norm.startswith(f"{root}/"):
                if len(root) > best_len:
                    best_name = svc.name
                    best_len = len(root)
        if best_name:
            return best_name
    parts = Path(file_path).parts
    return parts[0] if len(parts) > 1 else "project"


def _build_event_field_lookup(
    model: ProjectModel | None,
) -> tuple[dict[str, set[str]], dict[str, set[str]], dict[str, set[str]]]:
    """Build lookup maps: event_name -> topics, event_name -> fields, class_name -> events."""
    event_topics: dict[str, set[str]] = defaultdict(set)
    event_fields: dict[str, set[str]] = defaultdict(set)
    class_events: dict[str, set[str]] = defaultdict(set)

    if model is None:
        return event_topics, event_fields, class_events

    for ev in model.events:
        class_events[ev.name].add(ev.name)
        for fld in ev.fields:
            event_fields[ev.name].add(fld.name)

    for prod in model.kafka_producers:
        class_events[prod.class_name].add(prod.topic)
        if prod.event_type:
            class_events[prod.class_name].add(prod.event_type)
            event_topics[prod.event_type].add(prod.topic)
            class_events[prod.event_type].add(prod.topic)

    for cons in model.kafka_consumers:
        class_events[cons.class_name].add(cons.topic)
        if cons.event_type:
            class_events[cons.class_name].add(cons.event_type)
            event_topics[cons.event_type].add(cons.topic)
            class_events[cons.event_type].add(cons.topic)

    return event_topics, event_fields, class_events


def _collect_java_metadata(
    jt: JavaTypeInfo,
    symbol_text: str,
    event_topics: dict[str, set[str]],
    event_fields: dict[str, set[str]],
    class_events: dict[str, set[str]],
) -> tuple[list[str], list[str]]:
    events: set[str] = set(class_events.get(jt.name, set()))
    fields: set[str] = {f.name for f in jt.fields if "static" not in f.modifiers}

    # Check referenced event types in parameters, fields, and body text.
    for ev_name, topics in event_topics.items():
        if ev_name in symbol_text or any(t in symbol_text for t in topics):
            events.add(ev_name)
            events.update(topics)
            fields.update(event_fields.get(ev_name, set()))
    for ev_name, ef_set in event_fields.items():
        if ev_name in symbol_text or ev_name == jt.name:
            events.add(ev_name)
            events.update(event_topics.get(ev_name, set()))
            fields.update(ef_set)

    return sorted(events), sorted(fields)


def _format_chunk_text(
    *,
    service: str,
    file_path: str,
    chunk_kind: str,
    symbol_name: str | None,
    events: list[str],
    fields: list[str],
    body: str,
) -> str:
    header_parts = [f"service={service}", f"file={file_path}", f"kind={chunk_kind}"]
    if symbol_name:
        header_parts.append(f"symbol={symbol_name}")
    if events:
        header_parts.append(f"events={','.join(events)}")
    if fields:
        header_parts.append(f"fields={','.join(fields)}")
    header = " | ".join(header_parts)
    return f"[{header}]\n{body}".strip()


def _chunk_java_file(
    entry: IngestedFileEntry,
    project_id: str,
    service: str,
    lines: list[str],
    event_topics: dict[str, set[str]],
    event_fields: dict[str, set[str]],
    class_events: dict[str, set[str]],
) -> list[DocumentChunk]:
    chunks: list[DocumentChunk] = []
    types_raw = entry.parsed.data.get("types") or []
    if not types_raw:
        return chunks

    for jt_dict in types_raw:
        jt = JavaTypeInfo.model_validate(jt_dict)
        # Class summary chunk: from class start (or preceding Javadoc) up to first method or class end.
        cls_start = jt.line_start
        if jt.methods:
            first_method_line = min(m.line_start for m in jt.methods)
            cls_end = max(cls_start, first_method_line - 1)
        else:
            cls_end = jt.line_end

        cls_body = _slice_lines(lines, cls_start, cls_end)
        cls_events, cls_fields = _collect_java_metadata(
            jt, cls_body, event_topics, event_fields, class_events
        )
        chunks.append(
            DocumentChunk(
                chunk_id=_make_chunk_id(
                    project_id, entry.path, cls_start, cls_end, "class", jt.name
                ),
                project_id=project_id,
                pipeline="code",
                service=service,
                file_path=entry.path,
                file_name=Path(entry.path).name,
                line_start=cls_start,
                line_end=cls_end,
                chunk_kind="class",
                symbol_name=jt.name,
                events=cls_events,
                fields=cls_fields,
                text=_format_chunk_text(
                    service=service,
                    file_path=entry.path,
                    chunk_kind="class",
                    symbol_name=jt.name,
                    events=cls_events,
                    fields=cls_fields,
                    body=cls_body,
                ),
            )
        )

        # Method-level chunks (including class comment context if consumer/producer).
        for jm in jt.methods:
            m_body = _slice_lines(lines, jm.line_start, jm.line_end)
            m_context = f"{jt.comment or ''}\n{jm.comment or ''}\n{m_body}"
            m_events, m_fields = _collect_java_metadata(
                jt, m_context, event_topics, event_fields, class_events
            )
            symbol = f"{jt.name}.{jm.name}"
            chunks.append(
                DocumentChunk(
                    chunk_id=_make_chunk_id(
                        project_id,
                        entry.path,
                        jm.line_start,
                        jm.line_end,
                        "method",
                        symbol,
                    ),
                    project_id=project_id,
                    pipeline="code",
                    service=service,
                    file_path=entry.path,
                    file_name=Path(entry.path).name,
                    line_start=jm.line_start,
                    line_end=jm.line_end,
                    chunk_kind="method",
                    symbol_name=symbol,
                    events=m_events,
                    fields=m_fields,
                    text=_format_chunk_text(
                        service=service,
                        file_path=entry.path,
                        chunk_kind="method",
                        symbol_name=symbol,
                        events=m_events,
                        fields=m_fields,
                        body=f"{jt.comment + chr(10) if jt.comment else ''}{m_body}",
                    ),
                )
            )
    return chunks


def _chunk_yaml_or_properties(
    entry: IngestedFileEntry,
    project_id: str,
    service: str,
    lines: list[str],
    event_topics: dict[str, set[str]],
) -> list[DocumentChunk]:
    entries = entry.parsed.data.get("entries") or []
    if not entries:
        return []

    by_root: dict[str, list[dict]] = defaultdict(list)
    for item in entries:
        key_path = str(item.get("key_path") or "")
        root = key_path.split(".", 1)[0] if key_path else "root"
        by_root[root].append(item)

    all_topics = {t for ts in event_topics.values() for t in ts}
    chunks: list[DocumentChunk] = []
    for root_key, items in by_root.items():
        ls = min(int(i.get("line_start") or 1) for i in items)
        le = max(int(i.get("line_end") or ls) for i in items)
        body = _slice_lines(lines, ls, le)
        ev_hits = sorted(t for t in all_topics if t in body)
        fld_hits = [
            str(i["key_path"]).rsplit(".", 1)[-1]
            for i in items
            if i.get("key_path")
        ]
        chunks.append(
            DocumentChunk(
                chunk_id=_make_chunk_id(
                    project_id, entry.path, ls, le, "config_block", root_key
                ),
                project_id=project_id,
                pipeline="contract",
                service=service,
                file_path=entry.path,
                file_name=Path(entry.path).name,
                line_start=ls,
                line_end=le,
                chunk_kind="config_block",
                symbol_name=root_key,
                events=ev_hits,
                fields=fld_hits[:20],
                text=_format_chunk_text(
                    service=service,
                    file_path=entry.path,
                    chunk_kind="config_block",
                    symbol_name=root_key,
                    events=ev_hits,
                    fields=fld_hits[:10],
                    body=body,
                ),
            )
        )
    return chunks


_HISTORICAL_HINTS = ("incident", "postmortem", "changelog", "historical", "hotfix")


def _is_historical_markdown(file_path: str, title: str | None = None) -> bool:
    path_low = file_path.lower()
    if any(tok in path_low for tok in _HISTORICAL_HINTS):
        return True
    if title:
        t_low = title.lower()
        if any(tok in t_low for tok in ("incident", "postmortem", "past bug", "historical fix")):
            return True
    return False


def _chunk_markdown_file(
    entry: IngestedFileEntry,
    project_id: str,
    service: str,
    lines: list[str],
) -> list[DocumentChunk]:
    headings = entry.parsed.data.get("headings") or []
    if not headings:
        if not lines:
            return []
        body = "\n".join(lines)
        is_hist = _is_historical_markdown(entry.path)
        kind: ChunkKind = "incident" if is_hist else "markdown_section"
        pipe: PipelineKind = "historical" if is_hist else "business"
        return [
            DocumentChunk(
                chunk_id=_make_chunk_id(
                    project_id, entry.path, 1, len(lines), kind, "document"
                ),
                project_id=project_id,
                pipeline=pipe,
                service=service,
                file_path=entry.path,
                file_name=Path(entry.path).name,
                line_start=1,
                line_end=len(lines),
                chunk_kind=kind,
                symbol_name="document",
                text=_format_chunk_text(
                    service=service,
                    file_path=entry.path,
                    chunk_kind=kind,
                    symbol_name="document",
                    events=[],
                    fields=[],
                    body=body,
                ),
            )
        ]

    chunks: list[DocumentChunk] = []
    for idx, heading in enumerate(headings):
        ls = int(heading["line_start"])
        le = (
            int(headings[idx + 1]["line_start"]) - 1
            if idx + 1 < len(headings)
            else len(lines)
        )
        le = max(ls, le)
        title = str(heading["text"])
        body = _slice_lines(lines, ls, le)
        is_hist = _is_historical_markdown(entry.path, title)
        kind = "incident" if is_hist else "markdown_section"
        pipe = "historical" if is_hist else "business"
        chunks.append(
            DocumentChunk(
                chunk_id=_make_chunk_id(
                    project_id, entry.path, ls, le, kind, title
                ),
                project_id=project_id,
                pipeline=pipe,
                service=service,
                file_path=entry.path,
                file_name=Path(entry.path).name,
                line_start=ls,
                line_end=le,
                chunk_kind=kind,
                symbol_name=title,
                text=_format_chunk_text(
                    service=service,
                    file_path=entry.path,
                    chunk_kind=kind,
                    symbol_name=title,
                    events=[],
                    fields=[],
                    body=body,
                ),
            )
        )
    return chunks


def _chunk_whole_or_structured(
    entry: IngestedFileEntry,
    project_id: str,
    service: str,
    lines: list[str],
    chunk_kind: ChunkKind,
    pipeline: PipelineKind,
    symbol_name: str | None = None,
    fields: list[str] | None = None,
) -> DocumentChunk | None:
    if not lines:
        return None
    le = len(lines)
    body = "\n".join(lines)
    return DocumentChunk(
        chunk_id=_make_chunk_id(
            project_id, entry.path, 1, le, chunk_kind, symbol_name
        ),
        project_id=project_id,
        pipeline=pipeline,
        service=service,
        file_path=entry.path,
        file_name=Path(entry.path).name,
        line_start=1,
        line_end=le,
        chunk_kind=chunk_kind,
        symbol_name=symbol_name,
        fields=fields or [],
        text=_format_chunk_text(
            service=service,
            file_path=entry.path,
            chunk_kind=chunk_kind,
            symbol_name=symbol_name,
            events=[],
            fields=fields or [],
            body=body,
        ),
    )


def incident_to_chunk(incident: HistoricalIncident) -> DocumentChunk:
    """Convert a HistoricalIncident into an indexable `historical` pipeline DocumentChunk."""
    events = [incident.event] if incident.event else []
    fields = [incident.field] if incident.field else []
    body = (
        f"Incident {incident.incident_id} [{incident.severity}] ({incident.category}): {incident.title}\n"
        f"Summary: {incident.summary}\n"
        f"Root cause: {incident.root_cause}\n"
        f"Fix recommendation: {incident.fix_recommendation}"
    )
    return DocumentChunk(
        chunk_id=_make_chunk_id(
            incident.project_id,
            incident.file_path,
            incident.line_start,
            incident.line_end,
            "incident",
            incident.incident_id,
        ),
        project_id=incident.project_id,
        pipeline="historical",
        service=incident.service,
        file_path=incident.file_path,
        file_name=Path(incident.file_path).name,
        line_start=incident.line_start,
        line_end=incident.line_end,
        chunk_kind="incident",
        symbol_name=incident.incident_id,
        events=events,
        fields=fields,
        text=_format_chunk_text(
            service=incident.service,
            file_path=incident.file_path,
            chunk_kind="incident",
            symbol_name=incident.incident_id,
            events=events,
            fields=fields,
            body=body,
        ),
    )


def build_lineage_chunks(project_id: str, model: ProjectModel) -> list[DocumentChunk]:
    """Synthesize evidence-grounded `lineage` pipeline chunks from ProjectModel graph links."""
    chunks: list[DocumentChunk] = []

    for link in model.event_links:
        ev = link.evidence[0] if link.evidence else None
        if ev is None or not ev.file_path:
            continue
        events = [e for e in (link.topic, link.producer_event, link.consumer_event) if e]
        fields = [fc.field_name for fc in link.shared_fields]
        field_desc = ", ".join(
            f"{fc.field_name} (producer={fc.producer_unit or '?'}, consumer={fc.consumer_unit or '?'})"
            for fc in link.shared_fields
        )
        body = (
            f"Event lineage: Service {link.producer_service} -[:PRODUCES]-> topic {link.topic} "
            f"({link.producer_event or link.topic}) <-[:CONSUMES]- Service {link.consumer_service} "
            f"({link.consumer_event or link.topic}).\n"
            f"Shared fields: {field_desc or 'none'}."
        )
        chunks.append(
            DocumentChunk(
                chunk_id=_make_chunk_id(
                    project_id, ev.file_path, ev.line_start, ev.line_end, "lineage", f"link:{link.topic}"
                ),
                project_id=project_id,
                pipeline="lineage",
                service=link.consumer_service,
                file_path=ev.file_path,
                file_name=Path(ev.file_path).name,
                line_start=ev.line_start,
                line_end=ev.line_end,
                chunk_kind="lineage",
                symbol_name=f"lineage:{link.topic}",
                events=events,
                fields=fields,
                text=_format_chunk_text(
                    service=link.consumer_service,
                    file_path=ev.file_path,
                    chunk_kind="lineage",
                    symbol_name=f"lineage:{link.topic}",
                    events=events,
                    fields=fields,
                    body=body,
                ),
            )
        )

    for svc in model.services:
        ev = svc.evidence[0] if svc.evidence else None
        if ev is None or not ev.file_path:
            continue
        produced = [p.topic for p in model.kafka_producers if p.service == svc.name]
        consumed = [c.topic for c in model.kafka_consumers if c.service == svc.name]
        tables = [t.table_name for t in model.database_tables if t.service == svc.name]
        apis = [f"{ep.method} {ep.path}" for ep in model.endpoints if ep.service == svc.name]
        ev_list = sorted(set(produced + consumed))
        body = (
            f"Service topology for {svc.name}: "
            f"produces={produced or ['none']}; "
            f"consumes={consumed or ['none']}; "
            f"database_tables={tables or ['none']}; "
            f"apis={apis or ['none']}."
        )
        chunks.append(
            DocumentChunk(
                chunk_id=_make_chunk_id(
                    project_id, ev.file_path, ev.line_start, ev.line_end, "lineage", f"svc:{svc.name}"
                ),
                project_id=project_id,
                pipeline="lineage",
                service=svc.name,
                file_path=ev.file_path,
                file_name=Path(ev.file_path).name,
                line_start=ev.line_start,
                line_end=ev.line_end,
                chunk_kind="lineage",
                symbol_name=f"service_lineage:{svc.name}",
                events=ev_list,
                fields=[],
                text=_format_chunk_text(
                    service=svc.name,
                    file_path=ev.file_path,
                    chunk_kind="lineage",
                    symbol_name=f"service_lineage:{svc.name}",
                    events=ev_list,
                    fields=[],
                    body=body,
                ),
            )
        )

    return chunks


def chunk_inventory(
    inventory: IngestionInventory,
    *,
    project_id: str | None = None,
    project_model: ProjectModel | None = None,
    historical_incidents: Sequence[HistoricalIncident] | None = None,
) -> list[DocumentChunk]:
    """Split an ingested repository into code/contract/business/historical/lineage chunks."""
    pid = project_id or inventory.project_id or "default"
    event_topics, event_fields, class_events = _build_event_field_lookup(project_model)
    chunks: list[DocumentChunk] = []

    for entry in inventory.files:
        raw = entry.content or ""
        if not raw.strip():
            continue
        lines = raw.splitlines()
        service = _resolve_service_name(entry.path, project_model)

        if entry.file_type == "java":
            chunks.extend(
                _chunk_java_file(
                    entry, pid, service, lines, event_topics, event_fields, class_events
                )
            )
        elif entry.file_type in {"yaml", "properties"}:
            yaml_chunks = _chunk_yaml_or_properties(
                entry, pid, service, lines, event_topics
            )
            if yaml_chunks:
                chunks.extend(yaml_chunks)
            else:
                one = _chunk_whole_or_structured(
                    entry, pid, service, lines, "config_block", "contract", Path(entry.path).name
                )
                if one:
                    chunks.append(one)
        elif entry.file_type == "sql":
            tables = entry.parsed.data.get("tables") or []
            if tables:
                for tbl in tables:
                    ls, le = int(tbl["line_start"]), int(tbl["line_end"])
                    cols = [c["name"] for c in (tbl.get("columns") or [])]
                    body = _slice_lines(lines, ls, le)
                    chunks.append(
                        DocumentChunk(
                            chunk_id=_make_chunk_id(
                                pid, entry.path, ls, le, "sql_table", tbl["table_name"]
                            ),
                            project_id=pid,
                            pipeline="contract",
                            service=service,
                            file_path=entry.path,
                            file_name=Path(entry.path).name,
                            line_start=ls,
                            line_end=le,
                            chunk_kind="sql_table",
                            symbol_name=tbl["table_name"],
                            fields=cols,
                            text=_format_chunk_text(
                                service=service,
                                file_path=entry.path,
                                chunk_kind="sql_table",
                                symbol_name=tbl["table_name"],
                                events=[],
                                fields=cols,
                                body=body,
                            ),
                        )
                    )
            else:
                one = _chunk_whole_or_structured(
                    entry, pid, service, lines, "sql_table", "contract", Path(entry.path).stem
                )
                if one:
                    chunks.append(one)
        elif entry.file_type == "json":
            props = [p["name"] for p in (entry.parsed.data.get("schema_properties") or [])]
            keys = [k["name"] for k in (entry.parsed.data.get("keys") or [])]
            one = _chunk_whole_or_structured(
                entry,
                pid,
                service,
                lines,
                "schema",
                "contract",
                Path(entry.path).stem,
                fields=props or keys,
            )
            if one:
                chunks.append(one)
        elif entry.file_type == "openapi":
            one = _chunk_whole_or_structured(
                entry, pid, service, lines, "openapi", "contract", Path(entry.path).stem
            )
            if one:
                chunks.append(one)
        elif entry.file_type == "pom":
            one = _chunk_whole_or_structured(
                entry,
                pid,
                service,
                lines,
                "pom",
                "code",
                entry.parsed.data.get("artifact_id") or "pom",
            )
            if one:
                chunks.append(one)
        elif entry.file_type == "markdown":
            chunks.extend(_chunk_markdown_file(entry, pid, service, lines))
        else:
            one = _chunk_whole_or_structured(
                entry, pid, service, lines, "text", "code", Path(entry.path).name
            )
            if one:
                chunks.append(one)

    if project_model is not None:
        chunks.extend(build_lineage_chunks(pid, project_model))

    for inc in historical_incidents or ():
        scoped_inc = inc.model_copy(update={"project_id": pid})
        chunks.append(incident_to_chunk(scoped_inc))

    return chunks
