"""Neo4j knowledge graph persistence, multi-tenant isolation, impact analysis, and query expansion."""

from __future__ import annotations

from collections import Counter, deque
from typing import Any

from neo4j import GraphDatabase

from config import Settings, get_settings
from graph.models import (
    EdgeType,
    GraphBuildResponse,
    GraphEdge,
    GraphExpansionResult,
    GraphNode,
    ImpactAnalysisResponse,
    NodeLabel,
    ProjectKnowledgeGraph,
)

_VALID_LABELS: tuple[NodeLabel, ...] = (
    "Service",
    "Event",
    "Field",
    "Unit",
    "DatabaseTable",
    "API",
    "Rule",
)
_VALID_RELS: tuple[EdgeType, ...] = (
    "PRODUCES",
    "CONSUMES",
    "CONTAINS",
    "HAS_UNIT",
    "USES",
    "CALLS",
    "CONSTRAINS",
)


def _scalar_props(raw: dict[str, Any]) -> dict[str, Any]:
    """Keep Neo4j-safe primitive/list properties (drop None)."""
    clean: dict[str, Any] = {}
    for k, v in raw.items():
        if v is None:
            continue
        if isinstance(v, (str, int, float, bool)):
            clean[k] = v
        elif isinstance(v, list):
            clean[k] = [str(item) for item in v]
        else:
            clean[k] = str(v)
    return clean


class _InMemoryGraphBackend:
    """Thread-safe in-memory property graph backend with strict project_id scoping."""

    backend_name = "memory"

    def __init__(self) -> None:
        self._graphs: dict[str, ProjectKnowledgeGraph] = {}

    def upsert_graph(self, graph: ProjectKnowledgeGraph) -> None:
        self._graphs[graph.project_id] = graph.model_copy(deep=True)

    def get_project_graph(self, project_id: str) -> ProjectKnowledgeGraph | None:
        g = self._graphs.get(project_id)
        return g.model_copy(deep=True) if g is not None else None

    def delete_project(self, project_id: str) -> None:
        self._graphs.pop(project_id, None)

    def close(self) -> None:
        return None


class _Neo4jDriverBackend:
    """Live Neo4j Bolt driver backend executing parameterized multi-tenant Cypher."""

    backend_name = "neo4j"

    def __init__(self, driver: Any) -> None:
        self.driver = driver

    def upsert_graph(self, graph: ProjectKnowledgeGraph) -> None:
        pid = graph.project_id

        def _tx(tx: Any) -> None:
            tx.run("MATCH (n {project_id: $project_id}) DETACH DELETE n", project_id=pid)

            for label in _VALID_LABELS:
                rows = [
                    {
                        "node_id": n.node_id,
                        "name": n.name,
                        "props": _scalar_props(n.properties),
                    }
                    for n in graph.nodes
                    if n.label == label
                ]
                if rows:
                    tx.run(
                        f"UNWIND $rows AS row "
                        f"CREATE (n:{label} {{project_id: $project_id, node_id: row.node_id, name: row.name}}) "
                        f"SET n += row.props",
                        project_id=pid,
                        rows=rows,
                    )

            for rel_type in _VALID_RELS:
                rows = [
                    {
                        "source_id": e.source_id,
                        "target_id": e.target_id,
                        "props": _scalar_props(e.properties),
                    }
                    for e in graph.edges
                    if e.rel_type == rel_type
                ]
                if rows:
                    tx.run(
                        f"UNWIND $rows AS row "
                        f"MATCH (s {{project_id: $project_id, node_id: row.source_id}}), "
                        f"(t {{project_id: $project_id, node_id: row.target_id}}) "
                        f"CREATE (s)-[r:{rel_type} {{project_id: $project_id}}]->(t) "
                        f"SET r += row.props",
                        project_id=pid,
                        rows=rows,
                    )

        with self.driver.session() as session:
            session.execute_write(_tx)

    def get_project_graph(self, project_id: str) -> ProjectKnowledgeGraph | None:
        with self.driver.session() as session:
            node_rows = session.run(
                "MATCH (n {project_id: $project_id}) "
                "RETURN labels(n) AS labels, n.node_id AS node_id, n.name AS name, properties(n) AS props",
                project_id=project_id,
            ).data()
            if not node_rows:
                return None

            edge_rows = session.run(
                "MATCH (s {project_id: $project_id})-[r]->(t {project_id: $project_id}) "
                "WHERE r.project_id = $project_id "
                "RETURN s.node_id AS source_id, type(r) AS rel_type, t.node_id AS target_id, properties(r) AS props",
                project_id=project_id,
            ).data()

        nodes: list[GraphNode] = []
        for row in node_rows:
            labels = [lbl for lbl in (row.get("labels") or []) if lbl in _VALID_LABELS]
            if not labels:
                continue
            props = dict(row.get("props") or {})
            props.pop("project_id", None)
            props.pop("node_id", None)
            props.pop("name", None)
            nodes.append(
                GraphNode(
                    node_id=row["node_id"],
                    project_id=project_id,
                    label=labels[0],
                    name=row["name"],
                    properties=props,
                )
            )

        edges: list[GraphEdge] = []
        for row in edge_rows:
            rel_type = row.get("rel_type")
            if rel_type not in _VALID_RELS:
                continue
            props = dict(row.get("props") or {})
            props.pop("project_id", None)
            edges.append(
                GraphEdge(
                    project_id=project_id,
                    source_id=row["source_id"],
                    target_id=row["target_id"],
                    rel_type=rel_type,
                    properties=props,
                )
            )

        return ProjectKnowledgeGraph(
            project_id=project_id,
            nodes=nodes,
            edges=edges,
            node_counts_by_label=dict(Counter(n.label for n in nodes)),
            edge_counts_by_type=dict(Counter(e.rel_type for e in edges)),
        )

    def delete_project(self, project_id: str) -> None:
        with self.driver.session() as session:
            session.run("MATCH (n {project_id: $project_id}) DETACH DELETE n", project_id=project_id)

    def close(self) -> None:
        if hasattr(self.driver, "close"):
            self.driver.close()


class KnowledgeGraphStore:
    """Facade over Neo4j / in-memory backend providing graph storage, impact analysis, and expansion."""

    def __init__(
        self,
        *,
        driver: Any | None = None,
        settings: Settings | None = None,
    ) -> None:
        cfg = settings or get_settings()
        if driver is not None:
            self._backend: _InMemoryGraphBackend | _Neo4jDriverBackend = _Neo4jDriverBackend(driver)
            return

        mode = (cfg.neo4j_backend or "auto").lower()
        if mode == "memory":
            self._backend = _InMemoryGraphBackend()
            return

        if mode == "neo4j":
            drv = GraphDatabase.driver(
                cfg.neo4j_uri,
                auth=(cfg.neo4j_user, cfg.neo4j_password),
                connection_timeout=3.0,
            )
            drv.verify_connectivity()
            self._backend = _Neo4jDriverBackend(drv)
            return

        # `auto`: attempt live Neo4j connection cleanly, otherwise fall back to isolated in-memory graph.
        try:
            drv = GraphDatabase.driver(
                cfg.neo4j_uri,
                auth=(cfg.neo4j_user, cfg.neo4j_password),
                connection_timeout=1.5,
            )
            drv.verify_connectivity()
            self._backend = _Neo4jDriverBackend(drv)
        except Exception:
            self._backend = _InMemoryGraphBackend()

    @property
    def backend_name(self) -> str:
        return self._backend.backend_name

    def upsert_graph(self, graph: ProjectKnowledgeGraph) -> GraphBuildResponse:
        """Persist a ProjectKnowledgeGraph isolated by project_id."""
        self._backend.upsert_graph(graph)
        return GraphBuildResponse(
            project_id=graph.project_id,
            backend=self.backend_name,
            nodes_count=len(graph.nodes),
            edges_count=len(graph.edges),
            node_counts_by_label=dict(graph.node_counts_by_label),
            edge_counts_by_type=dict(graph.edge_counts_by_type),
        )

    def get_project_graph(self, project_id: str) -> ProjectKnowledgeGraph | None:
        """Return serialized subgraph belonging strictly to project_id."""
        return self._backend.get_project_graph(project_id)

    def delete_project(self, project_id: str) -> None:
        """Delete all nodes and edges belonging to project_id."""
        self._backend.delete_project(project_id)

    def close(self) -> None:
        self._backend.close()

    @staticmethod
    def _index_graph(graph: ProjectKnowledgeGraph) -> dict[str, Any]:
        node_by_id = {n.node_id: n for n in graph.nodes}
        out_edges: dict[str, list[GraphEdge]] = {}
        in_edges: dict[str, list[GraphEdge]] = {}
        for edge in graph.edges:
            out_edges.setdefault(edge.source_id, []).append(edge)
            in_edges.setdefault(edge.target_id, []).append(edge)
        return {"node_by_id": node_by_id, "out": out_edges, "in": in_edges}

    @staticmethod
    def _find_seed_nodes(graph: ProjectKnowledgeGraph, target: str) -> list[GraphNode]:
        needle = target.strip().lower()
        if not needle:
            return []

        exact: list[GraphNode] = []
        partial: list[GraphNode] = []
        for node in graph.nodes:
            candidates = [
                node.name,
                str(node.properties.get("topic") or ""),
                str(node.properties.get("event_name") or ""),
                str(node.properties.get("field_name") or ""),
                str(node.properties.get("table_name") or ""),
                str(node.properties.get("path") or ""),
                str(node.properties.get("service") or ""),
            ]
            lows = [c.lower() for c in candidates if c]
            if any(needle == item for item in lows):
                exact.append(node)
            elif any(needle in item or item in needle for item in lows if len(item) >= 3):
                partial.append(node)
        return exact or partial

    @staticmethod
    def _collect_evidence(node: GraphNode, target_list: list[dict[str, Any]], seen: set[tuple[str, int, int]]) -> None:
        fp = node.properties.get("file_path")
        ls = node.properties.get("line_start")
        le = node.properties.get("line_end")
        if isinstance(fp, str) and fp and isinstance(ls, int) and isinstance(le, int):
            key = (fp, ls, le)
            if key not in seen:
                seen.add(key)
                target_list.append(
                    {
                        "node_label": node.label,
                        "node_name": node.name,
                        "file_path": fp,
                        "line_start": ls,
                        "line_end": le,
                    }
                )

    def analyze_impact(self, project_id: str, target: str) -> ImpactAnalysisResponse:
        """Trace affected downstream services, APIs, events, fields, tables, and rules for target."""
        graph = self.get_project_graph(project_id)
        if graph is None:
            return ImpactAnalysisResponse(
                project_id=project_id,
                target=target,
                target_kind="not_found",
            )

        seeds = self._find_seed_nodes(graph, target)
        if not seeds:
            return ImpactAnalysisResponse(
                project_id=project_id,
                target=target,
                target_kind="not_found",
            )

        idx = self._index_graph(graph)
        node_by_id: dict[str, GraphNode] = idx["node_by_id"]
        out_edges: dict[str, list[GraphEdge]] = idx["out"]
        in_edges: dict[str, list[GraphEdge]] = idx["in"]

        target_kind = seeds[0].label
        svc_queue: deque[str] = deque()
        visited_svcs: set[str] = set()
        affected_services: list[str] = []
        affected_events: list[str] = []
        affected_fields: list[str] = []
        affected_tables: list[str] = []
        affected_apis: list[str] = []
        constraining_rules: list[str] = []
        propagation_paths: list[str] = []
        evidence_refs: list[dict[str, Any]] = []
        seen_ev: set[tuple[str, int, int]] = set()

        def enqueue_service(svc_id: str) -> None:
            if svc_id not in visited_svcs and svc_id in node_by_id:
                visited_svcs.add(svc_id)
                svc_queue.append(svc_id)
                snode = node_by_id[svc_id]
                if snode.name not in affected_services:
                    affected_services.append(snode.name)
                self._collect_evidence(snode, evidence_refs, seen_ev)

        def record_event_and_fields(ev_id: str, include_all_fields: bool) -> None:
            ev_node = node_by_id.get(ev_id)
            if ev_node is None:
                return
            ev_label = ev_node.name
            if ev_label not in affected_events:
                affected_events.append(ev_label)
            if include_all_fields:
                for ce in out_edges.get(ev_id, []):
                    if ce.rel_type == "CONTAINS" and ce.target_id in node_by_id:
                        fnode = node_by_id[ce.target_id]
                        if fnode.name not in affected_fields:
                            affected_fields.append(fnode.name)
                        self._collect_evidence(fnode, evidence_refs, seen_ev)
                        for re_edge in in_edges.get(fnode.node_id, []):
                            if re_edge.rel_type == "CONSTRAINS" and re_edge.source_id in node_by_id:
                                rnode = node_by_id[re_edge.source_id]
                                if rnode.name not in constraining_rules:
                                    constraining_rules.append(rnode.name)

        # Resolve initial seeds to events and services.
        for seed in seeds:
            self._collect_evidence(seed, evidence_refs, seen_ev)
            if seed.label == "Service":
                enqueue_service(seed.node_id)
            elif seed.label == "Event":
                record_event_and_fields(seed.node_id, include_all_fields=True)
                for ie in in_edges.get(seed.node_id, []):
                    if ie.rel_type in {"PRODUCES", "CONSUMES"}:
                        snode = node_by_id.get(ie.source_id)
                        if snode:
                            enqueue_service(snode.node_id)
                            propagation_paths.append(f"{snode.name} -[:{ie.rel_type}]-> {seed.name}")
            elif seed.label == "Field":
                if seed.name not in affected_fields:
                    affected_fields.append(seed.name)
                for re_edge in in_edges.get(seed.node_id, []):
                    if re_edge.rel_type == "CONSTRAINS" and re_edge.source_id in node_by_id:
                        rnode = node_by_id[re_edge.source_id]
                        if rnode.name not in constraining_rules:
                            constraining_rules.append(rnode.name)
                for ie in in_edges.get(seed.node_id, []):
                    if ie.rel_type == "CONTAINS":
                        ev_node = node_by_id.get(ie.source_id)
                        if ev_node:
                            record_event_and_fields(ev_node.node_id, include_all_fields=False)
                            propagation_paths.append(f"{ev_node.name} -[:CONTAINS]-> {seed.name}")
                            for svc_edge in in_edges.get(ev_node.node_id, []):
                                if svc_edge.rel_type in {"PRODUCES", "CONSUMES"}:
                                    snode = node_by_id.get(svc_edge.source_id)
                                    if snode:
                                        enqueue_service(snode.node_id)
                                        propagation_paths.append(
                                            f"{snode.name} -[:{svc_edge.rel_type}]-> {ev_node.name}"
                                        )
            elif seed.label == "DatabaseTable":
                if seed.name not in affected_tables:
                    affected_tables.append(seed.name)
                for ie in in_edges.get(seed.node_id, []):
                    if ie.rel_type == "USES" and ie.source_id in node_by_id:
                        snode = node_by_id[ie.source_id]
                        enqueue_service(snode.node_id)
                        propagation_paths.append(f"{snode.name} -[:USES]-> {seed.name}")
            elif seed.label == "API":
                if seed.name not in affected_apis:
                    affected_apis.append(seed.name)
                for oe in out_edges.get(seed.node_id, []):
                    if oe.rel_type == "CALLS" and oe.target_id in node_by_id:
                        snode = node_by_id[oe.target_id]
                        enqueue_service(snode.node_id)
                        propagation_paths.append(f"{seed.name} -[:CALLS]-> {snode.name}")
            elif seed.label == "Rule":
                if seed.name not in constraining_rules:
                    constraining_rules.append(seed.name)
                for oe in out_edges.get(seed.node_id, []):
                    if oe.rel_type == "CONSTRAINS" and oe.target_id in node_by_id:
                        fnode = node_by_id[oe.target_id]
                        if fnode.name not in affected_fields:
                            affected_fields.append(fnode.name)
                        for ie in in_edges.get(fnode.node_id, []):
                            if ie.rel_type == "CONTAINS" and ie.source_id in node_by_id:
                                ev_node = node_by_id[ie.source_id]
                                record_event_and_fields(ev_node.node_id, include_all_fields=False)
                                for svc_edge in in_edges.get(ev_node.node_id, []):
                                    if svc_edge.rel_type in {"PRODUCES", "CONSUMES"}:
                                        enqueue_service(svc_edge.source_id)

        # Traverse downstream from all impacted services via PRODUCES -> Event <- CONSUMES, USES, and CALLS.
        while svc_queue:
            svc_id = svc_queue.popleft()
            svc_node = node_by_id[svc_id]

            # Database tables used by impacted service.
            for oe in out_edges.get(svc_id, []):
                if oe.rel_type == "USES" and oe.target_id in node_by_id:
                    tnode = node_by_id[oe.target_id]
                    if tnode.name not in affected_tables:
                        affected_tables.append(tnode.name)
                    self._collect_evidence(tnode, evidence_refs, seen_ev)
                    p = f"{svc_node.name} -[:USES]-> {tnode.name}"
                    if p not in propagation_paths:
                        propagation_paths.append(p)

                # Events produced or consumed by impacted service.
                elif oe.rel_type == "PRODUCES" and oe.target_id in node_by_id:
                    ev_node = node_by_id[oe.target_id]
                    record_event_and_fields(
                        ev_node.node_id,
                        include_all_fields=(target_kind in {"Service", "Event", "DatabaseTable", "API"}),
                    )
                    for ce in in_edges.get(ev_node.node_id, []):
                        if ce.rel_type == "CONSUMES" and ce.source_id in node_by_id:
                            consumer_node = node_by_id[ce.source_id]
                            p = f"{svc_node.name} -[:PRODUCES]-> {ev_node.name} <-[:CONSUMES]- {consumer_node.name}"
                            if p not in propagation_paths:
                                propagation_paths.append(p)
                            enqueue_service(consumer_node.node_id)

                elif oe.rel_type == "CONSUMES" and oe.target_id in node_by_id:
                    ev_node = node_by_id[oe.target_id]
                    record_event_and_fields(
                        ev_node.node_id,
                        include_all_fields=(target_kind in {"Service", "DatabaseTable", "API"}),
                    )

            # APIs calling this service + outbound APIs originating from this service.
            for ie in in_edges.get(svc_id, []):
                if ie.rel_type == "CALLS" and ie.source_id in node_by_id:
                    anode = node_by_id[ie.source_id]
                    if anode.name not in affected_apis:
                        affected_apis.append(anode.name)
                    self._collect_evidence(anode, evidence_refs, seen_ev)

            for node in graph.nodes:
                if node.label == "API" and node.properties.get("source_service") == svc_node.name:
                    if node.name not in affected_apis:
                        affected_apis.append(node.name)
                    for oe in out_edges.get(node.node_id, []):
                        if oe.rel_type == "CALLS" and oe.target_id in node_by_id:
                            dst_svc = node_by_id[oe.target_id]
                            enqueue_service(dst_svc.node_id)
                            p = f"{svc_node.name} --({node.name})--> {dst_svc.name}"
                            if p not in propagation_paths:
                                propagation_paths.append(p)

        return ImpactAnalysisResponse(
            project_id=project_id,
            target=target,
            target_kind=target_kind,
            affected_services=affected_services,
            affected_apis=affected_apis,
            affected_events=affected_events,
            affected_fields=affected_fields,
            affected_tables=affected_tables,
            constraining_rules=constraining_rules,
            propagation_paths=propagation_paths,
            evidence_refs=evidence_refs,
        )

    def expand_for_query(
        self,
        project_id: str,
        query: str,
        *,
        seed_service: str | None = None,
        seed_event: str | None = None,
        seed_field: str | None = None,
    ) -> GraphExpansionResult:
        """Expand query + metadata hints via Neo4j relationships to retrieve cross-service context."""
        graph = self.get_project_graph(project_id)
        if graph is None:
            return GraphExpansionResult(project_id=project_id)

        seed_candidates: list[str] = []
        for s in (seed_service, seed_event, seed_field):
            if s:
                seed_candidates.append(s)

        q_low = query.lower()
        for node in graph.nodes:
            for key in (
                node.name,
                str(node.properties.get("topic") or ""),
                str(node.properties.get("event_name") or ""),
                str(node.properties.get("field_name") or ""),
                str(node.properties.get("table_name") or ""),
            ):
                k_low = key.strip().lower()
                if len(k_low) >= 3 and k_low in q_low and key not in seed_candidates:
                    seed_candidates.append(key)

        svcs: list[str] = []
        evs: list[str] = []
        flds: list[str] = []
        tbls: list[str] = []
        apis: list[str] = []
        rules: list[str] = []
        paths: list[str] = []

        for seed in seed_candidates[:8]:
            impact = self.analyze_impact(project_id, seed)
            for item in impact.affected_services:
                if item not in svcs:
                    svcs.append(item)
            for item in impact.affected_events:
                if item not in evs:
                    evs.append(item)
            for item in impact.affected_fields:
                if item not in flds:
                    flds.append(item)
            for item in impact.affected_tables:
                if item not in tbls:
                    tbls.append(item)
            for item in impact.affected_apis:
                if item not in apis:
                    apis.append(item)
            for item in impact.constraining_rules:
                if item not in rules:
                    rules.append(item)
            for item in impact.propagation_paths:
                if item not in paths:
                    paths.append(item)

        expansion_terms: list[str] = []
        for seq in (svcs, evs, flds[:6], tbls):
            for term in seq:
                if term not in expansion_terms:
                    expansion_terms.append(term)

        return GraphExpansionResult(
            project_id=project_id,
            seed_entities=seed_candidates,
            matched_services=svcs,
            matched_events=evs,
            matched_fields=flds,
            matched_tables=tbls,
            matched_apis=apis,
            matched_rules=rules,
            expansion_terms=expansion_terms,
            lineage_paths=paths,
        )
