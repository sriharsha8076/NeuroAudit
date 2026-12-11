"""Tests for S14 Neo4j knowledge graph, multi-tenant isolation, impact analysis, and graph-assisted RAG."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from config import Settings
from graph import KnowledgeGraphStore, build_knowledge_graph
from ingestion.ingestor import ingest_directory
from main import app
from project_intelligence import extract_project_model
from project_intelligence.models import (
    BusinessInvariantRuleInfo,
    EvidenceSpan,
    ProjectModel,
    ServiceApiCallInfo,
    ServiceInfo,
)
from retrieval import HybridRetriever

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_CHARGESPHERE = REPO_ROOT / "demo" / "chargesphere"


class _FakeResult:
    def __init__(self, rows: list[dict[str, Any]] | None = None) -> None:
        self._rows = rows or []

    def data(self) -> list[dict[str, Any]]:
        return self._rows


class _FakeSession:
    def __init__(self, driver: "_FakeNeo4jDriver") -> None:
        self._driver = driver

    def __enter__(self) -> "_FakeSession":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def execute_write(self, fn: Any) -> Any:
        return fn(self)

    def run(self, query: str, **params: Any) -> _FakeResult:
        self._driver.queries.append((query, params))
        if "CREATE (n:" in query:
            label = query.split("CREATE (n:", 1)[1].split(" ", 1)[0]
            pid = params["project_id"]
            store = self._driver.nodes.setdefault(pid, {})
            for row in params["rows"]:
                store[row["node_id"]] = {
                    "labels": [label],
                    "node_id": row["node_id"],
                    "name": row["name"],
                    "props": {**row["props"], "project_id": pid, "node_id": row["node_id"], "name": row["name"]},
                }
            return _FakeResult([])
        if "CREATE (s)-[r:" in query:
            rel_type = query.split("CREATE (s)-[r:", 1)[1].split(" ", 1)[0]
            pid = params["project_id"]
            rels = self._driver.edges.setdefault(pid, [])
            for row in params["rows"]:
                rels.append(
                    {
                        "source_id": row["source_id"],
                        "rel_type": rel_type,
                        "target_id": row["target_id"],
                        "props": {**row["props"], "project_id": pid},
                    }
                )
            return _FakeResult([])
        if "DETACH DELETE" in query:
            pid = params["project_id"]
            self._driver.nodes.pop(pid, None)
            self._driver.edges.pop(pid, None)
            return _FakeResult([])
        if "RETURN labels(n)" in query:
            pid = params["project_id"]
            return _FakeResult(list(self._driver.nodes.get(pid, {}).values()))
        if "RETURN s.node_id AS source_id" in query:
            pid = params["project_id"]
            return _FakeResult(list(self._driver.edges.get(pid, [])))
        return _FakeResult([])


class _FakeNeo4jDriver:
    def __init__(self) -> None:
        self.queries: list[tuple[str, dict[str, Any]]] = []
        self.nodes: dict[str, dict[str, dict[str, Any]]] = {}
        self.edges: dict[str, list[dict[str, Any]]] = {}

    def session(self) -> _FakeSession:
        return _FakeSession(self)

    def close(self) -> None:
        return None


def test_knowledge_graph_schema_populated_for_chargesphere() -> None:
    """Verify all 7 AGENTS.md node labels and relationships are built from demo/chargesphere."""
    inv = ingest_directory(DEMO_CHARGESPHERE, source_ref="demo/chargesphere", project_id="cs-graph")
    model = extract_project_model(inv)
    graph = build_knowledge_graph(model, project_id="cs-graph")

    expected_labels = {"Service", "Event", "Field", "Unit", "DatabaseTable", "API", "Rule"}
    expected_rels = {"PRODUCES", "CONSUMES", "CONTAINS", "HAS_UNIT", "USES", "CALLS", "CONSTRAINS"}
    assert expected_labels <= set(graph.node_counts_by_label.keys())
    assert expected_rels <= set(graph.edge_counts_by_type.keys())

    # Every node and edge is strictly stamped with project_id.
    assert all(n.project_id == "cs-graph" for n in graph.nodes)
    assert all(e.project_id == "cs-graph" for e in graph.edges)

    # Verify cross-service Kafka lineage connects through shared Event nodes.
    node_by_id = {n.node_id: n for n in graph.nodes}
    produced = {
        (node_by_id[e.source_id].name, node_by_id[e.target_id].name)
        for e in graph.edges
        if e.rel_type == "PRODUCES"
    }
    consumed = {
        (node_by_id[e.source_id].name, node_by_id[e.target_id].name)
        for e in graph.edges
        if e.rel_type == "CONSUMES"
    }
    assert ("charging-service", "energy.consumed") in produced
    assert ("billing-service", "energy.consumed") in consumed
    assert ("billing-service", "payment.captured") in produced
    assert ("settlement-service", "payment.captured") in consumed

    # Check Rule -> Field constraint accuracy (TIMEZONE should not constrain `energy`).
    energy_field_ids = {
        n.node_id for n in graph.nodes if n.label == "Field" and n.name == "energy"
    }
    energy_rule_names = {
        node_by_id[e.source_id].name
        for e in graph.edges
        if e.rel_type == "CONSTRAINS" and e.target_id in energy_field_ids
    }
    assert any("ENERGY_UNIT" in r for r in energy_rule_names)
    assert not any("TIMEZONE" in r for r in energy_rule_names)


def test_neo4j_cypher_persistence_and_multi_tenant_isolation() -> None:
    """Verify parameterized Cypher writes, multi-tenant project_id scoping, and outbound API edges."""
    driver = _FakeNeo4jDriver()
    store = KnowledgeGraphStore(driver=driver)
    assert store.backend_name == "neo4j"

    inv = ingest_directory(DEMO_CHARGESPHERE, source_ref="demo/chargesphere", project_id="proj-a")
    model_a = extract_project_model(inv)
    # Include an explicit outbound ServiceApiCallInfo as well as controller endpoints.
    span = EvidenceSpan(file_path="BillingClient.java", line_start=12, line_end=18)
    model_a.api_calls.append(
        ServiceApiCallInfo(
            source_service="billing-service",
            target_service="settlement-service",
            client_kind="RestTemplate",
            target_expression="http://settlement-service/api/settlements",
            evidence=span,
        )
    )
    graph_a = build_knowledge_graph(model_a, project_id="proj-a")
    res_a = store.upsert_graph(graph_a)
    assert res_a.backend == "neo4j"
    assert res_a.nodes_count == len(graph_a.nodes)

    model_b = ProjectModel(
        project_id="proj-b",
        source_type="dir",
        source_ref="custom",
        services=[ServiceInfo(name="ledger-service", root_path="ledger-service")],
        invariant_rules=[
            BusinessInvariantRuleInfo(
                name="ledger_balance",
                lhs_field="debit",
                operator="<=",
                rhs_field="credit",
                source_file="rules.md",
                service="ledger-service",
                evidence=span,
            )
        ],
    )
    graph_b = build_knowledge_graph(model_b, project_id="proj-b")
    store.upsert_graph(graph_b)

    loaded_a = store.get_project_graph("proj-a")
    loaded_b = store.get_project_graph("proj-b")
    assert loaded_a is not None and loaded_b is not None
    assert "ledger-service" not in {n.name for n in loaded_a.nodes}
    assert "charging-service" not in {n.name for n in loaded_b.nodes}

    # Verify parameterized Cypher used project_id filter on queries.
    assert any("$project_id" in q and p.get("project_id") == "proj-a" for q, p in driver.queries)

    # Deleting proj-a leaves proj-b intact.
    store.delete_project("proj-a")
    assert store.get_project_graph("proj-a") is None
    assert store.get_project_graph("proj-b") is not None


def test_impact_analysis_answers_affected_services_apis_and_data() -> None:
    """Verify impact analysis traverses multi-hop service, API, event, field, and DB dependencies."""
    store = KnowledgeGraphStore(settings=Settings(NEO4J_BACKEND="memory"))
    inv = ingest_directory(DEMO_CHARGESPHERE, source_ref="demo/chargesphere", project_id="imp-demo")
    model = extract_project_model(inv)
    store.upsert_graph(build_knowledge_graph(model, project_id="imp-demo"))

    impact = store.analyze_impact("imp-demo", "energy")
    assert impact.target_kind == "Field"
    assert set(impact.affected_services) == {
        "charging-service",
        "billing-service",
        "settlement-service",
    }
    assert "energy.consumed" in impact.affected_events
    assert "payment.captured" in impact.affected_events
    assert "settlements" in impact.affected_tables
    assert "POST /api/charging/sessions" in impact.affected_apis
    assert "GET /api/billing/records/{sessionId}" in impact.affected_apis
    assert "GET /api/settlements/{paymentId}" in impact.affected_apis
    assert any("energy.consumed" in p and "billing-service" in p for p in impact.propagation_paths)
    assert len(impact.evidence_refs) >= 1

    # Query by DatabaseTable name as well.
    tbl_impact = store.analyze_impact("imp-demo", "settlements")
    assert tbl_impact.target_kind == "DatabaseTable"
    assert "settlement-service" in tbl_impact.affected_services
    assert "GET /api/settlements/{paymentId}" in tbl_impact.affected_apis


def test_graph_assisted_rag_retrieval_expands_cross_service_context() -> None:
    """Verify HybridRetriever indexes the knowledge graph and expands downstream context cleanly."""
    cfg = Settings(QDRANT_LOCATION=":memory:", EMBEDDING_BACKEND="local", NEO4J_BACKEND="memory")
    retriever = HybridRetriever(settings=cfg)

    inv = ingest_directory(DEMO_CHARGESPHERE, source_ref="demo/chargesphere", project_id="grag-proj")
    model = extract_project_model(inv)
    retriever.index_project("grag-proj", inv, project_model=model)

    results, expansion = retriever.search_with_graph(
        "grag-proj",
        "how energy unit flows downstream",
        top_k=6,
    )
    assert "charging-service" in expansion.matched_services
    assert "billing-service" in expansion.matched_services
    assert "settlement-service" in expansion.matched_services
    assert "settlements" in expansion.matched_tables
    assert len(results) >= 1
    assert any(r.chunk.service in {"billing-service", "settlement-service"} for r in results)

    # Strict project isolation in graph expansion: querying another project ID yields empty expansion.
    other_results, other_exp = retriever.search_with_graph("other-proj", "energy", top_k=4)
    assert other_results == []
    assert other_exp.matched_services == []


def test_graph_fastapi_endpoints_build_query_and_analyze_impact() -> None:
    """Exercise /graph/build/zip, /graph/{project_id}, /graph/impact, and /rag/query?expand_graph=true."""
    proc = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "archive", "--format=zip", "main:demo/chargesphere"],
        capture_output=True,
        check=True,
    )
    client = TestClient(app)

    build_resp = client.post(
        "/graph/build/zip",
        files={"file": ("chargesphere.zip", proc.stdout, "application/zip")},
        data={"project_id": "api-s14"},
    )
    assert build_resp.status_code == 200
    bjson = build_resp.json()
    assert bjson["project_id"] == "api-s14"
    assert bjson["nodes_count"] > 10
    assert bjson["edges_count"] > 10
    assert set(bjson["node_counts_by_label"].keys()) >= {
        "Service", "Event", "Field", "Unit", "DatabaseTable", "API", "Rule"
    }

    get_resp = client.get("/graph/api-s14")
    assert get_resp.status_code == 200
    assert len(get_resp.json()["nodes"]) == bjson["nodes_count"]

    missing_resp = client.get("/graph/nonexistent-project-id")
    assert missing_resp.status_code == 404

    impact_resp = client.post(
        "/graph/impact",
        json={"project_id": "api-s14", "target": "energy.consumed"},
    )
    assert impact_resp.status_code == 200
    ij = impact_resp.json()
    assert "billing-service" in ij["affected_services"]
    assert "settlement-service" in ij["affected_services"]
    assert "settlements" in ij["affected_tables"]
    assert "GET /api/billing/records/{sessionId}" in ij["affected_apis"]

    rag_idx = client.post(
        "/rag/index/zip",
        files={"file": ("chargesphere.zip", proc.stdout, "application/zip")},
        data={"project_id": "api-s14"},
    )
    assert rag_idx.status_code == 200

    rag_q = client.post(
        "/rag/query",
        json={
            "project_id": "api-s14",
            "query": "energy billing consumer",
            "top_k": 5,
            "expand_graph": True,
        },
    )
    assert rag_q.status_code == 200
    rq = rag_q.json()
    assert rq["graph_expansion"] is not None
    assert "billing-service" in rq["graph_expansion"]["matched_services"]
