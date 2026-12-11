"""Tests for S15: Five RAG pipelines (Code, Contract, Business, Historical, Lineage) and router."""

from __future__ import annotations

import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from config import Settings
from embeddings.bge_m3 import LocalSemanticEmbedder
from ingestion.ingestor import ingest_directory
from main import app, get_hybrid_retriever
from project_intelligence import extract_project_model
from retrieval import (
    BusinessRagPipeline,
    CodeRagPipeline,
    ContractRagPipeline,
    FivePipelineRagEngine,
    HistoricalIncident,
    HistoricalRagPipeline,
    HybridRetriever,
    LineageRagPipeline,
    RagPipelineRouter,
    RetrievalFilters,
    chunk_inventory,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_CHARGESPHERE = REPO_ROOT / "demo" / "chargesphere"


def _sample_incident(project_id: str) -> HistoricalIncident:
    return HistoricalIncident(
        incident_id="INC-2026-001",
        project_id=project_id,
        category="UNIT_MISMATCH",
        service="billing-service",
        event="energy.consumed",
        field="energy",
        title="Wh vs kWh billing multiplier incident",
        summary="billing-service treated upstream Wh reading as kWh causing 1000x overbilling",
        root_cause="Producer emitted Wh unit while consumer multiplied raw energy by kWh tariff",
        fix_recommendation="Normalize incoming energy by event.unit before multiplying tariff",
        file_path="billing-service/src/main/java/com/chargesphere/billing/service/BillingService.java",
        line_start=45,
        line_end=58,
        severity="CRITICAL",
    )


def test_router_routes_queries_to_intended_pipelines() -> None:
    """Router dispatches code, contract, business, historical, lineage, and multi-aspect queries accurately."""
    router = RagPipelineRouter()

    d_code = router.route("@KafkaListener EnergyConsumedListener method implementation")
    assert d_code.selected_pipelines[0] == "code"

    d_contract = router.route("application.yml topic config and schema.sql table contract")
    assert d_contract.selected_pipelines[0] == "contract"

    d_business = router.route("business rule domain invariant refund <= captured policy")
    assert d_business.selected_pipelines[0] == "business"

    d_hist = router.route("past incident root cause postmortem previous fix")
    assert d_hist.selected_pipelines[0] == "historical"

    d_lin = router.route("which downstream services are affected upstream event flow lineage graph")
    assert d_lin.selected_pipelines[0] == "lineage"

    # Multi-aspect query activates both code implementation and business policy.
    d_multi = router.route("how SettlementService Java implementation enforces currency business rule")
    assert {"code", "business"} <= set(d_multi.selected_pipelines)

    # Explicit override narrows strictly to requested pipeline.
    d_explicit = router.route("anything", explicit_pipeline="historical")
    assert d_explicit.selected_pipelines == ["historical"]
    assert d_explicit.intent == "explicit_historical"


def test_chunker_produces_all_five_pipeline_types(tmp_path: Path) -> None:
    """Chunking produces code, contract, business, historical, and lineage chunks with evidence."""
    repo = tmp_path / "mini-repo"
    (repo / "billing-service").mkdir(parents=True)
    # Minimal mirror + historical postmortem doc.
    (repo / "POSTMORTEM-incidents.md").write_text(
        "# Past Incidents\n\n## Incident INC-01 Currency Scale\nFixed paise vs rupees scaling.\n",
        encoding="utf-8",
    )
    inv_demo = ingest_directory(DEMO_CHARGESPHERE, source_ref="demo/chargesphere", project_id="p5")
    model_demo = extract_project_model(inv_demo)
    chunks = chunk_inventory(
        inv_demo,
        project_id="p5",
        project_model=model_demo,
        historical_incidents=[_sample_incident("p5")],
    )
    inv_doc = ingest_directory(repo, source_ref="docs", project_id="p5-doc")
    doc_chunks = chunk_inventory(inv_doc, project_id="p5-doc")

    assert {"code", "contract", "business", "historical", "lineage"} <= {c.pipeline for c in chunks}
    assert any(c.pipeline == "historical" and c.chunk_kind == "incident" for c in doc_chunks)
    assert any(c.pipeline == "lineage" and "energy.consumed" in c.events for c in chunks)


def test_five_scoped_pipelines_and_routed_engine_isolation() -> None:
    """Each scoped pipeline returns strictly its own pipeline type and honors project isolation."""
    cfg = Settings(QDRANT_LOCATION=":memory:", EMBEDDING_BACKEND="local", NEO4J_BACKEND="memory")
    retriever = HybridRetriever(embedder=LocalSemanticEmbedder(), settings=cfg)

    inv = ingest_directory(DEMO_CHARGESPHERE, source_ref="demo/chargesphere", project_id="proj-5p")
    model = extract_project_model(inv)
    retriever.index_project("proj-5p", inv, project_model=model)
    inc_chunks = retriever.index_incidents("proj-5p", [_sample_incident("proj-5p")])
    assert len(inc_chunks) == 1

    # Individual scoped pipeline checks:
    code_hits = CodeRagPipeline(retriever).retrieve("proj-5p", "EnergyConsumedListener consumer", top_k=3)
    assert code_hits and all(h.chunk.pipeline == "code" for h in code_hits)

    contract_hits = ContractRagPipeline(retriever).retrieve("proj-5p", "settlements sql table application.yml", top_k=5)
    assert contract_hits and all(h.chunk.pipeline == "contract" for h in contract_hits)

    biz_hits = BusinessRagPipeline(retriever).retrieve("proj-5p", "domain rules unit tariff", top_k=5)
    assert biz_hits and all(h.chunk.pipeline == "business" for h in biz_hits)

    hist_hits = HistoricalRagPipeline(retriever).retrieve("proj-5p", "Wh kWh incident root cause", top_k=3)
    assert hist_hits and all(h.chunk.pipeline == "historical" for h in hist_hits)
    assert hist_hits[0].chunk.symbol_name == "INC-2026-001"

    lin_hits = LineageRagPipeline(retriever).retrieve("proj-5p", "energy.consumed charging-service lineage", top_k=3)
    assert lin_hits and all(h.chunk.pipeline == "lineage" for h in lin_hits)

    # Full routed engine preserves all existing code chunks after incident indexing too.
    engine = FivePipelineRagEngine(retriever)
    hits_hist, dec_hist, pipe_counts, _exp = engine.query(
        "proj-5p",
        "past incident root cause fix for overbilling",
        top_k=3,
    )
    assert dec_hist.selected_pipelines[0] == "historical"
    assert pipe_counts.get("historical", 0) >= 1
    assert any(h.chunk.pipeline == "historical" for h in hits_hist)

    # Project isolation: incidents in proj-5p must not appear in proj-other.
    other_hits, _, _, _ = engine.query("proj-other", "INC-2026-001 past incident", top_k=5)
    assert other_hits == []


def test_rag_route_and_incident_fastapi_endpoints() -> None:
    """Exercise /rag/route, /rag/index/incidents, and routed /rag/query end-to-end."""
    cfg = Settings(QDRANT_LOCATION=":memory:", EMBEDDING_BACKEND="local", NEO4J_BACKEND="memory")
    test_retriever = HybridRetriever(embedder=LocalSemanticEmbedder(), settings=cfg)
    app.dependency_overrides[get_hybrid_retriever] = lambda: test_retriever
    try:
        client = TestClient(app)

        route_resp = client.post(
            "/rag/route",
            json={"query": "which downstream services and tables are affected upstream of energy.consumed"},
        )
        assert route_resp.status_code == 200
        assert route_resp.json()["selected_pipelines"][0] == "lineage"

        zip_bytes = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "archive", "--format=zip", "main:demo/chargesphere"],
            capture_output=True,
            check=True,
        ).stdout
        idx_resp = client.post(
            "/rag/index/zip",
            files={"file": ("chargesphere.zip", zip_bytes, "application/zip")},
            data={"project_id": "api-s15"},
        )
        assert idx_resp.status_code == 200

        inc_resp = client.post(
            "/rag/index/incidents",
            json={
                "project_id": "api-s15",
                "incidents": [_sample_incident("api-s15").model_dump()],
            },
        )
        assert inc_resp.status_code == 200
        assert inc_resp.json()["incidents_indexed"] == 1

        q_hist = client.post(
            "/rag/query",
            json={
                "project_id": "api-s15",
                "query": "previous incident root cause fix overbilling",
                "top_k": 3,
                "use_router": True,
            },
        )
        assert q_hist.status_code == 200
        body = q_hist.json()
        assert body["route"]["selected_pipelines"][0] == "historical"
        assert body["pipeline_hits"]["historical"] >= 1
        assert any(r["chunk"]["pipeline"] == "historical" for r in body["results"])

        q_lin = client.post(
            "/rag/query",
            json={
                "project_id": "api-s15",
                "query": "downstream service lineage for payment.captured",
                "top_k": 4,
                "expand_graph": True,
                "use_router": True,
            },
        )
        assert q_lin.status_code == 200
        lin_body = q_lin.json()
        assert lin_body["route"]["selected_pipelines"][0] == "lineage"
        assert lin_body["graph_expansion"] is not None
        assert "settlement-service" in lin_body["graph_expansion"]["matched_services"]
    finally:
        app.dependency_overrides.clear()
